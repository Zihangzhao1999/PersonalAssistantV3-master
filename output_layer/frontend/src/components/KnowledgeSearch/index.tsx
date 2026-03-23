// Presentation component for the primary knowledge Q&A experience plus related-record fallback.

import React, { useState } from "react";
import { Alert, Button, Card, Empty, Input, List, Space, Tag, Typography } from "antd";

export default function KnowledgeSearch({
  onSearch,
  answer,
  results,
  errorMessage,
  fallbackMessage,
  loading
}: {
  onSearch: (query: string) => void;
  answer: Record<string, any> | null;
  results: Array<Record<string, any>>;
  errorMessage: string;
  fallbackMessage: string;
  loading: boolean;
}) {
  const [query, setQuery] = useState("");

  return (
    <Card title="Knowledge Q&A">
      <Space.Compact style={{ width: "100%", marginBottom: 16 }}>
        <Input
          value={query}
          placeholder="Ask about a document, customer, project, or topic"
          onChange={(event) => setQuery(event.target.value)}
          onPressEnter={() => onSearch(query)}
        />
        <Button type="primary" onClick={() => onSearch(query)} loading={loading}>
          Ask
        </Button>
      </Space.Compact>
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        {errorMessage ? <Alert type="error" showIcon message={errorMessage} /> : null}
        {fallbackMessage ? <Alert type="warning" showIcon message={fallbackMessage} /> : null}
        {answer ? (
          <Card type="inner" title="Answer" loading={loading}>
            <Space direction="vertical" size="middle" style={{ width: "100%" }}>
              <Space wrap>
                <Tag color="blue">sources: {answer.sources?.length || 0}</Tag>
                <Tag color="gold">confidence: {Math.round((answer.confidence || 0) * 100)}%</Tag>
              </Space>
              <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>
                {answer.answer}
              </Typography.Paragraph>
              {Array.isArray(answer.follow_up_questions) && answer.follow_up_questions.length ? (
                <div>
                  <Typography.Text strong>Suggested follow-ups</Typography.Text>
                  <List
                    size="small"
                    dataSource={answer.follow_up_questions}
                    renderItem={(item) => <List.Item>{item}</List.Item>}
                  />
                </div>
              ) : null}
              {Array.isArray(answer.sources) && answer.sources.length ? (
                <div>
                  <Typography.Text strong>Sources</Typography.Text>
                  <List
                    size="small"
                    dataSource={answer.sources}
                    renderItem={(item) => (
                      <List.Item>
                        <List.Item.Meta
                          title={
                            <Space wrap>
                              <span>{item.source || item.original_event_id || "source"}</span>
                              {item.source_category ? <Tag>{item.source_category}</Tag> : null}
                              {item.confidence ? <Tag color="purple">{Math.round(item.confidence * 100)}%</Tag> : null}
                            </Space>
                          }
                          description={item.content_preview || item.summary || ""}
                        />
                      </List.Item>
                    )}
                  />
                </div>
              ) : null}
            </Space>
          </Card>
        ) : null}
        <Card type="inner" title="Related Records" loading={loading}>
          {/* Structured results remain visible as supporting context even when the answer path succeeds. */}
          {results.length === 0 ? (
            <Empty description="Related records will appear here." />
          ) : (
            <List
              dataSource={results}
              renderItem={(item) => (
                <List.Item>
                  <List.Item.Meta
                    title={
                      <Space wrap>
                        <span>{item.source || item.original_event_id || "record"}</span>
                        {item.source_category ? <Tag>{item.source_category}</Tag> : null}
                        {item.timestamp ? <Tag color="default">{item.timestamp}</Tag> : null}
                      </Space>
                    }
                    description={item.content_preview || item.summary || ""}
                  />
                </List.Item>
              )}
            />
          )}
        </Card>
      </Space>
    </Card>
  );
}
