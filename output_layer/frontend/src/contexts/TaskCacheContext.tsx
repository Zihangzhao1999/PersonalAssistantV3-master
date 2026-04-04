import React from "react";
import { formatApiError, getTasks, TaskPayload } from "../services/api";

type ViewKey = "open" | "all";

type TaskCacheEntry = {
  data: TaskPayload | null;
  error: string;
  loading: boolean;
  lastFetchedAt: number | null;
};

type TaskCacheContextValue = {
  entries: Record<ViewKey, TaskCacheEntry>;
  ensureTasks: (includeCompleted: boolean) => void;
  refreshTasks: (includeCompleted: boolean) => void;
};

const TASK_CACHE_TTL_MS = 30 * 60 * 1000;

function createEmptyEntry(): TaskCacheEntry {
  return {
    data: null,
    error: "",
    loading: false,
    lastFetchedAt: null,
  };
}

function viewKeyFrom(includeCompleted: boolean): ViewKey {
  return includeCompleted ? "all" : "open";
}

function isFresh(entry: TaskCacheEntry): boolean {
  return entry.lastFetchedAt !== null && Date.now() - entry.lastFetchedAt < TASK_CACHE_TTL_MS;
}

const TaskCacheContext = React.createContext<TaskCacheContextValue | null>(null);

export function TaskCacheProvider({ children }: { children: React.ReactNode }) {
  const [entries, setEntries] = React.useState<Record<ViewKey, TaskCacheEntry>>({
    open: createEmptyEntry(),
    all: createEmptyEntry(),
  });
  const entriesRef = React.useRef(entries);
  const inflightRef = React.useRef<Record<ViewKey, Promise<void> | null>>({
    open: null,
    all: null,
  });

  React.useEffect(() => {
    entriesRef.current = entries;
  }, [entries]);

  const fetchTasksForView = React.useCallback((includeCompleted: boolean, force = false) => {
    const key = viewKeyFrom(includeCompleted);
    const current = entriesRef.current[key];
    if (!force && isFresh(current)) {
      return inflightRef.current[key] ?? Promise.resolve();
    }
    if (inflightRef.current[key]) {
      return inflightRef.current[key] as Promise<void>;
    }

    setEntries((previous) => ({
      ...previous,
      [key]: {
        ...previous[key],
        loading: true,
      },
    }));

    const request = getTasks(includeCompleted)
      .then((data) => {
        setEntries((previous) => ({
          ...previous,
          [key]: {
            data,
            error: "",
            loading: false,
            lastFetchedAt: Date.now(),
          },
        }));
      })
      .catch((error) => {
        const message = formatApiError(error);
        setEntries((previous) => ({
          ...previous,
          [key]: {
            ...previous[key],
            error: message,
            loading: false,
          },
        }));
      })
      .finally(() => {
        inflightRef.current[key] = null;
      });

    inflightRef.current[key] = request;
    return request;
  }, []);

  const ensureTasks = React.useCallback(
    (includeCompleted: boolean) => {
      const key = viewKeyFrom(includeCompleted);
      const current = entriesRef.current[key];
      if (!current.data || !isFresh(current)) {
        void fetchTasksForView(includeCompleted);
      }
    },
    [fetchTasksForView],
  );

  const refreshTasks = React.useCallback(
    (includeCompleted: boolean) => {
      void fetchTasksForView(includeCompleted, true);
    },
    [fetchTasksForView],
  );

  React.useEffect(() => {
    void fetchTasksForView(false);
  }, [fetchTasksForView]);

  React.useEffect(() => {
    const timers: number[] = [];
    (["open", "all"] as ViewKey[]).forEach((key) => {
      const entry = entries[key];
      if (!entry.lastFetchedAt) {
        return;
      }
      const delay = Math.max(0, entry.lastFetchedAt + TASK_CACHE_TTL_MS - Date.now());
      const timer = window.setTimeout(() => {
        void fetchTasksForView(key === "all", true);
      }, delay);
      timers.push(timer);
    });
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer));
    };
  }, [entries, fetchTasksForView]);

  return (
    <TaskCacheContext.Provider value={{ entries, ensureTasks, refreshTasks }}>
      {children}
    </TaskCacheContext.Provider>
  );
}

export function useSharedTaskPayload(includeCompleted: boolean) {
  const context = React.useContext(TaskCacheContext);
  if (!context) {
    throw new Error("useSharedTaskPayload must be used inside TaskCacheProvider.");
  }

  const { entries, ensureTasks, refreshTasks } = context;
  const key = viewKeyFrom(includeCompleted);
  const entry = entries[key];

  React.useEffect(() => {
    ensureTasks(includeCompleted);
  }, [ensureTasks, includeCompleted]);

  return {
    payload: entry.data,
    loading: entry.loading && !entry.data,
    error: entry.data ? "" : entry.error,
    refreshing: entry.loading && Boolean(entry.data),
    lastFetchedAt: entry.lastFetchedAt,
    refresh: () => refreshTasks(includeCompleted),
  };
}
