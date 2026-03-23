import React from "react";
import RiskRadar from "../components/RiskRadar";
import { getRisks, RiskPayload } from "../services/api";
import { useApiResource } from "../hooks/useApiResource";

export default function Risks({ refreshToken }: { refreshToken: number }) {
  const payload = useApiResource<RiskPayload>(() => getRisks(), [refreshToken]);

  return (
    <RiskRadar
      risks={payload.data}
      loading={payload.status === "loading"}
      error={payload.status === "error" ? payload.error : ""}
    />
  );
}
