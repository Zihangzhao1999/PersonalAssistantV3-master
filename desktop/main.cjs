const { app, BrowserWindow, dialog, shell } = require("electron");
const { spawn, spawnSync } = require("node:child_process");
const http = require("node:http");
const path = require("node:path");

const FRONTEND_URL = "http://127.0.0.1:3000/";
let mainWindow = null;
let supervisorProcess = null;
let quitting = false;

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

app.whenReady().then(async () => {
  startSupervisor();
  try {
    await waitForUrl(FRONTEND_URL);
    await createWindow();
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
