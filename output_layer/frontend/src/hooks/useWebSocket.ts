// Lightweight hook that keeps one websocket connection alive for live output updates.

import { useEffect, useState } from "react";
import { connectWebSocket } from "../services/websocket";

type LiveMessage = {
  channel: string;
  payload: any;
};

export function useWebSocket(url: string) {
  const [connected, setConnected] = useState(false);
  const [latestMessage, setLatestMessage] = useState<LiveMessage | null>(null);

  useEffect(() => {
    // The hook intentionally stores only the latest event because page components
    // refetch their own state instead of replaying every message locally.
    const socket = connectWebSocket(url);
    socket.onopen = () => {
      setConnected(true);
      socket.send("ping");
    };
    socket.onmessage = (event) => {
      try {
        setLatestMessage(JSON.parse(event.data));
      } catch (_error) {
        setLatestMessage({ channel: "system", payload: { raw: event.data } });
      }
    };
    socket.onclose = () => setConnected(false);
    socket.onerror = () => setConnected(false);
    return () => socket.close();
  }, [url]);

  return { connected, latestMessage };
}
