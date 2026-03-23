import React from "react";
import BriefingReader from "../components/BriefingReader";
import { BriefingPayload, getBriefings } from "../services/api";
import { useApiResource } from "../hooks/useApiResource";

export default function Briefings({ refreshToken }: { refreshToken: number }) {
  const payload = useApiResource<BriefingPayload>(() => getBriefings(), [refreshToken]);

  return (
    <BriefingReader
      payload={payload.data}
      loading={payload.status === "loading"}
      error={payload.status === "error" ? payload.error : ""}
    />
  );
}
