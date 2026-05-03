export type SkylarUpdaterStatus =
  | "idle"
  | "unsupported"
  | "checking"
  | "available"
  | "not-available"
  | "downloading"
  | "downloaded"
  | "installing"
  | "error";

export type SkylarUpdateInfo = {
  version?: string;
  releaseDate?: string;
  releaseName?: string;
  releaseNotes?: unknown;
  [key: string]: unknown;
};

export type SkylarUpdateProgress = {
  percent?: number;
  transferred?: number;
  total?: number;
  bytesPerSecond?: number;
};

export type SkylarUpdateState = {
  supported: boolean;
  status: SkylarUpdaterStatus | string;
  message: string;
  version: string;
  feedUrl: string;
  updateInfo?: SkylarUpdateInfo | null;
  progress?: SkylarUpdateProgress | null;
  error?: string | null;
};

export type SkylarUpdaterBridge = {
  getState: () => Promise<SkylarUpdateState>;
  checkForUpdates: () => Promise<SkylarUpdateState>;
  downloadUpdate: () => Promise<SkylarUpdateState>;
  installUpdate: () => Promise<SkylarUpdateState>;
  onStatus: (callback: (state: SkylarUpdateState) => void) => () => void;
};

declare global {
  interface Window {
    skylarUpdater?: SkylarUpdaterBridge;
  }
}

export {};
