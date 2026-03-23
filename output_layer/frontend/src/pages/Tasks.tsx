import React from "react";
import TaskCenter from "../components/TaskCenter";
import { getTasks, TaskPayload } from "../services/api";
import { useApiResource } from "../hooks/useApiResource";

export default function Tasks({ refreshToken }: { refreshToken: number }) {
  const payload = useApiResource<TaskPayload>(() => getTasks(), [refreshToken]);

  return (
    <TaskCenter
      payload={payload.data}
      loading={payload.status === "loading"}
      error={payload.status === "error" ? payload.error : ""}
    />
  );
}
