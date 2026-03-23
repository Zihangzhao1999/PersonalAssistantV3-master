import { useEffect, useState } from "react";
import { formatApiError, getOutputHealth } from "../services/api";

export function useOutputApiHealth() {
  const [healthy, setHealthy] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;

    const probe = async () => {
      try {
        await getOutputHealth();
        if (!cancelled) {
          setHealthy(true);
          setError("");
        }
      } catch (probeError) {
        if (!cancelled) {
          setHealthy(false);
          setError(formatApiError(probeError, "Output API is unreachable."));
        }
      }
    };

    probe().catch(() => undefined);
    const intervalId = window.setInterval(() => {
      probe().catch(() => undefined);
    }, 15000);

    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
    };
  }, []);

  return { healthy, error };
}
