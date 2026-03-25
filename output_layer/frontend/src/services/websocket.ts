function resolveApiBase() {
  const configured = (import.meta as any).env?.VITE_API_BASE_URL;
  if (configured) {
    return configured;
  }
  return "http://127.0.0.1:8002";
}

export function buildWebSocketUrl(): string {
  const configured = (import.meta as any).env?.VITE_WS_URL;
  if (configured) {
    return configured;
  }
  return "ws://127.0.0.1:8002/ws";
}

export function connectWebSocket(url: string): WebSocket {
  return new WebSocket(url);
}
