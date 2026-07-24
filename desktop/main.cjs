const { app, BrowserWindow, dialog, ipcMain, shell } = require("electron");
const { autoUpdater } = require("electron-updater");
const { spawn, spawnSync } = require("node:child_process");
const http = require("node:http");
const path = require("node:path");

const FRONTEND_URL = "http://127.0.0.1:3000/";
const DEFAULT_UPDATE_FEED_URL = "https://skylar-updates-prod.oss-us-west-1.aliyuncs.com/skylar/releases/latest/";
let mainWindow = null;
let supervisorProcess = null;
let quitting = false;
let updaterConfigured = false;
let updaterState = {
  supported: false,
  status: "idle",
  message: "Update checks are only available in the packaged desktop app.",
  version: "",
  feedUrl: DEFAULT_UPDATE_FEED_URL,
  updateInfo: null,
  progress: null,
  error: null
};

function resourceRoot() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, "app");
  }
  return path.resolve(__dirname, "..");
}

function userDataDir() {
  return app.getPath("userData");
}

function bundledPython() {
  const runtimeRoot = app.isPackaged
    ? path.join(process.resourcesPath, "runtime", "python")
    : path.resolve(__dirname, "runtime", "python");
  const candidates = process.platform === "win32"
    ? [path.join(runtimeRoot, "Scripts", "python.exe"), path.join(runtimeRoot, "python.exe")]
    : [path.join(runtimeRoot, "bin", "python"), path.join(runtimeRoot, "bin", "python3")];
  return candidates.find((candidate) => require("node:fs").existsSync(candidate));
}

function pythonCommand() {
  return process.env.PYTHON_BIN || bundledPython() || (process.platform === "win32" ? "python" : "python3");
}

function supervisorArgs(command) {
  return [
    path.join(resourceRoot(), "scripts", "desktop_supervisor.py"),
    command,
    "--user-data",
    userDataDir(),
    "--resource-root",
    resourceRoot()
  ];
}

function supervisorEnv() {
  return {
    ...process.env,
    SKYLAR_PACKAGED: "1",
    AGENT_ANALYSIS_APP_NAME: "Skylar",
    SKYLAR_USER_DATA_DIR: userDataDir(),
    SKYLAR_RESOURCE_ROOT: resourceRoot(),
    AGENT_ANALYSIS_SECRETS_DIR: path.join(userDataDir(), "secrets"),
    APP_DATA_DIR: path.join(userDataDir(), "data"),
    PYTHONIOENCODING: "utf-8",
    PYTHONUTF8: "1"
  };
}

function updateFeedUrl() {
  return process.env.SKYLAR_UPDATE_URL || DEFAULT_UPDATE_FEED_URL;
}

function setUpdaterState(patch) {
  updaterState = {
    ...updaterState,
    ...patch,
    supported: app.isPackaged,
    version: app.getVersion(),
    feedUrl: updateFeedUrl()
  };
  for (const window of BrowserWindow.getAllWindows()) {
    window.webContents.send("skylar-updater:status", updaterState);
  }
  return updaterState;
}

function configureUpdater() {
  if (updaterConfigured) {
    return;
  }
  updaterConfigured = true;
  autoUpdater.autoDownload = false;
  autoUpdater.autoInstallOnAppQuit = false;
  autoUpdater.setFeedURL({
    provider: "generic",
    url: updateFeedUrl()
  });

  autoUpdater.on("checking-for-update", () => {
    setUpdaterState({
      status: "checking",
      message: "Checking for updates...",
      progress: null,
      error: null
    });
  });
  autoUpdater.on("update-available", (info) => {
    setUpdaterState({
      status: "available",
      message: `Skylar ${info.version || "update"} is available.`,
      updateInfo: info,
      progress: null,
      error: null
    });
  });
  autoUpdater.on("update-not-available", (info) => {
    setUpdaterState({
      status: "not-available",
      message: "Skylar is up to date.",
      updateInfo: info,
      progress: null,
      error: null
    });
  });
  autoUpdater.on("download-progress", (progress) => {
    setUpdaterState({
      status: "downloading",
      message: `Downloading update ${Math.round(progress.percent || 0)}%...`,
      progress,
      error: null
    });
  });
  autoUpdater.on("update-downloaded", (info) => {
    setUpdaterState({
      status: "downloaded",
      message: "Update downloaded. Restarting Skylar to install...",
      updateInfo: info,
      progress: null,
      error: null
    });
    setTimeout(() => installDownloadedUpdate(), 900);
  });
  autoUpdater.on("error", (error) => {
    setUpdaterState({
      status: "error",
      message: "Unable to complete update.",
      error: error?.message || String(error)
    });
  });
  autoUpdater.on("before-quit-for-update", () => {
    quitting = true;
    stopSupervisor();
  });
}

async function checkForUpdates(manual = true) {
  if (!app.isPackaged) {
    return setUpdaterState({
      supported: false,
      status: "unsupported",
      message: "Update checks are available after installing the packaged Skylar desktop app."
    });
  }
  configureUpdater();
  try {
    await autoUpdater.checkForUpdates();
  } catch (error) {
    setUpdaterState({
      status: "error",
      message: manual ? "Unable to check for updates." : "Automatic update check failed.",
      error: error?.message || String(error)
    });
  }
  return updaterState;
}

async function downloadUpdate() {
  if (!app.isPackaged) {
    return checkForUpdates(true);
  }
  configureUpdater();
  try {
    setUpdaterState({
      status: "downloading",
      message: "Downloading update...",
      progress: null,
      error: null
    });
    await autoUpdater.downloadUpdate();
  } catch (error) {
    setUpdaterState({
      status: "error",
      message: "Unable to download update.",
      error: error?.message || String(error)
    });
  }
  return updaterState;
}

function installDownloadedUpdate() {
  if (!app.isPackaged) {
    return updaterState;
  }
  setUpdaterState({
    status: "installing",
    message: "Installing update and restarting Skylar...",
    error: null
  });
  quitting = true;
  stopSupervisor();
  setTimeout(() => autoUpdater.quitAndInstall(false, true), 250);
  return updaterState;
}

function registerUpdaterIpc() {
  ipcMain.handle("skylar-updater:get-state", () => updaterState);
  ipcMain.handle("skylar-updater:check", () => checkForUpdates(true));
  ipcMain.handle("skylar-updater:download", () => downloadUpdate());
  ipcMain.handle("skylar-updater:install", () => installDownloadedUpdate());
}

function waitForUrl(url, timeoutMs = 90000) {
  const startedAt = Date.now();
  return new Promise((resolve, reject) => {
    const probe = () => {
      const req = http.get(url, (res) => {
        res.resume();
        if (res.statusCode && res.statusCode >= 200 && res.statusCode < 500) {
          resolve(true);
          return;
        }
        retry();
      });
      req.on("error", retry);
      req.setTimeout(2000, () => {
        req.destroy();
        retry();
      });
    };
    const retry = () => {
      if (Date.now() - startedAt > timeoutMs) {
        reject(new Error(`Timed out waiting for ${url}`));
        return;
      }
      setTimeout(probe, 1000);
    };
    probe();
  });
}

function startSupervisor() {
  const py = pythonCommand();
  supervisorProcess = spawn(py, supervisorArgs("start"), {
    cwd: resourceRoot(),
    env: supervisorEnv(),
    stdio: "ignore",
    windowsHide: true
  });
  supervisorProcess.on("exit", (code) => {
    if (!quitting && code && code !== 0) {
      dialog.showErrorBox("Skylar failed to start", `The local runtime exited with code ${code}. Check logs in ${path.join(userDataDir(), "data", "formal-runtime")}.`);
    }
  });
}

function stopSupervisor() {
  quitting = true;
  try {
    spawnSync(pythonCommand(), supervisorArgs("stop"), {
      cwd: resourceRoot(),
      env: supervisorEnv(),
      stdio: "ignore",
      windowsHide: true,
      timeout: 30000
    });
  } catch (_error) {
    // Best-effort cleanup only; the OS will reap the Electron process itself.
  }
}

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 960,
    minWidth: 1100,
    minHeight: 720,
    title: "Skylar",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      preload: path.join(__dirname, "preload.cjs")
    }
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });
  await mainWindow.loadURL(FRONTEND_URL);
}

const singleInstanceLock = app.requestSingleInstanceLock();
if (!singleInstanceLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) {
        mainWindow.restore();
      }
      mainWindow.focus();
    }
  });
}

app.whenReady().then(async () => {
  setUpdaterState({
    supported: app.isPackaged,
    status: app.isPackaged ? "idle" : "unsupported",
    message: app.isPackaged ? "Ready to check for updates." : "Update checks are available after installing Skylar."
  });
  registerUpdaterIpc();
  startSupervisor();
  try {
    await waitForUrl(FRONTEND_URL);
    await createWindow();
    if (app.isPackaged) {
      setTimeout(() => checkForUpdates(false), 3000);
    }
  } catch (error) {
    dialog.showErrorBox("Skylar startup timeout", `${error.message}\n\nLogs: ${path.join(userDataDir(), "data", "formal-runtime")}`);
    app.quit();
  }
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) {
    createWindow();
  }
});

app.on("before-quit", () => {
  stopSupervisor();
});
