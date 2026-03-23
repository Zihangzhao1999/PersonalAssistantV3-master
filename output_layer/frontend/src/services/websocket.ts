export function buildWebSocketUrl(): string {
  const configured = (import.meta as any).env?.VITE_WS_URL;
  if (configured) {
    return configured;
  }
  const apiBase = (import.meta as any).env?.VITE_API_BASE_URL || "http://127.0.0.1:8002";
  if (apiBase.startsWith("https://")) {
    return apiBase.replace("https://", "wss://") + "/ws";
  }
  return apiBase.replace("http://", "ws://") + "/ws";
}

export function connectWebSocket(url: string): WebSocket {
  return new WebSocket(url);
}
