const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("skylarUpdater", {
  getState: () => ipcRenderer.invoke("skylar-updater:get-state"),
  checkForUpdates: () => ipcRenderer.invoke("skylar-updater:check"),
  downloadUpdate: () => ipcRenderer.invoke("skylar-updater:download"),
  installUpdate: () => ipcRenderer.invoke("skylar-updater:install"),
  onStatus: (callback) => {
    if (typeof callback !== "function") {
      return () => undefined;
    }
    const listener = (_event, payload) => callback(payload);
    ipcRenderer.on("skylar-updater:status", listener);
    return () => ipcRenderer.removeListener("skylar-updater:status", listener);
  }
});
