import React from "react";
import TaskCenter from "../components/TaskCenter";
import { useSharedTaskPayload } from "../contexts/TaskCacheContext";

export default function Tasks() {
  const [includeCompleted, setIncludeCompleted] = React.useState(false);
  const payload = useSharedTaskPayload(includeCompleted);

  return (
    <TaskCenter
      payload={payload.payload}
      loading={payload.loading}
      error={payload.error}
      includeCompleted={includeCompleted}
      onIncludeCompletedChange={setIncludeCompleted}
    />
  );
}
