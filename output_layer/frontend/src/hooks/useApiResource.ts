import { DependencyList, useEffect, useState } from "react";
import { formatApiError } from "../services/api";

export type ApiResourceState<T> = {
  status: "loading" | "ready" | "error";
  data: T | null;
  error: string;
};

export function useApiResource<T>(loader: () => Promise<T>, deps: DependencyList): ApiResourceState<T> {
  const [state, setState] = useState<ApiResourceState<T>>({
    status: "loading",
    data: null,
    error: ""
  });

  useEffect(() => {
    let cancelled = false;
    setState({ status: "loading", data: null, error: "" });

    loader()
      .then((data) => {
        if (!cancelled) {
          setState({ status: "ready", data, error: "" });
        }
      })
      .catch((error) => {
        if (!cancelled) {
          setState({
            status: "error",
            data: null,
            error: formatApiError(error)
          });
        }
      });

    return () => {
      cancelled = true;
    };
  }, deps);

  return state;
}
