import React from "react";
import { Card, Col, Row } from "antd";
import BriefingReader from "../components/BriefingReader";
import RiskRadar from "../components/RiskRadar";
import TaskCenter from "../components/TaskCenter";
import { BriefingPayload, getBriefings, getRisks, getTasks, RiskPayload, TaskPayload } from "../services/api";
import { useApiResource } from "../hooks/useApiResource";

export default function Dashboard({ refreshToken }: { refreshToken: number }) {
  const risks = useApiResource<RiskPayload>(() => getRisks(), [refreshToken]);
  const tasks = useApiResource<TaskPayload>(() => getTasks(), [refreshToken]);
  const briefings = useApiResource<BriefingPayload>(() => getBriefings(), [refreshToken]);

  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={12}>
        <RiskRadar
          risks={risks.data}
          loading={risks.status === "loading"}
          error={risks.status === "error" ? risks.error : ""}
        />
      </Col>
      <Col xs={24} xl={12}>
        <TaskCenter
          payload={tasks.data}
          loading={tasks.status === "loading"}
          error={tasks.status === "error" ? tasks.error : ""}
        />
      </Col>
      <Col span={24}>
        <Card bodyStyle={{ padding: 0 }}>
          <div style={{ padding: 24 }}>
            <BriefingReader
              payload={briefings.data}
              loading={briefings.status === "loading"}
              error={briefings.status === "error" ? briefings.error : ""}
            />
          </div>
        </Card>
      </Col>
    </Row>
  );
}
