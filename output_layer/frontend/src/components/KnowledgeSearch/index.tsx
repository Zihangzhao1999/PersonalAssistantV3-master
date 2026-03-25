// Presentation component for the primary knowledge Q&A experience plus related-record fallback.

import React, { useState } from "react";
import { Alert, Button, Card, Col, Empty, Input, List, Row, Space, Tag, Typography } from "antd";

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
    <div className="section-stack">
      <Card className="surface-panel search-hero" title="Knowledge Q&A">
        <div className="section-copy" style={{ marginBottom: 18 }}>
          <span className="section-label">Enterprise search</span>
          <Typography.Title level={2} className="panel-title">
            Search with natural language
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Ask about customers, projects, documents, or operational signals and inspect grounded answers with source evidence.
          </Typography.Paragraph>
        </div>
        <div className="search-bar">
          <Input
            value={query}
            placeholder="Ask about a document, customer, project, or topic"
            onChange={(event) => setQuery(event.target.value)}
            onPressEnter={() => onSearch(query)}
          />
          <Button type="primary" onClick={() => onSearch(query)} loading={loading}>
            Ask Skylar
          </Button>
        </div>
      </Card>
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        {errorMessage ? <Alert type="error" showIcon message={errorMessage} /> : null}
        {fallbackMessage ? <Alert type="warning" showIcon message={fallbackMessage} /> : null}
        <Row gutter={[18, 18]}>
          <Col xs={24} xl={15}>
            {answer ? (
              <Card className="surface-panel answer-shell" title="Answer" loading={loading}>
                <Space direction="vertical" size="large" style={{ width: "100%" }}>
                  <div className="stacked-meta">
                    <Tag className="subtle-tag">sources {answer.sources?.length || 0}</Tag>
                    <Tag className="subtle-tag">confidence {Math.round((answer.confidence || 0) * 100)}%</Tag>
                  </div>
                  <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0, lineHeight: 1.85, fontSize: 15 }}>
                    {answer.answer}
                  </Typography.Paragraph>
                  {Array.isArray(answer.follow_up_questions) && answer.follow_up_questions.length ? (
                    <div>
                      <Typography.Text strong>Suggested follow-ups</Typography.Text>
                      <List
                        className="record-list"
                        size="small"
                        dataSource={answer.follow_up_questions}
                        renderItem={(item) => <List.Item>{item}</List.Item>}
                      />
                    </div>
                  ) : null}
                </Space>
              </Card>
            ) : (
              <Card className="surface-panel empty-card" title="Answer">
                <Empty description="Ask a question to see a grounded answer." />
              </Card>
            )}
          </Col>
          <Col xs={24} xl={9}>
            <Card className="surface-panel related-shell" title="Sources" loading={loading}>
              {Array.isArray(answer?.sources) && answer.sources.length ? (
                <List
                  className="record-list"
                  size="small"
                  dataSource={answer.sources}
                  renderItem={(item) => (
                    <List.Item>
                      <List.Item.Meta
                        title={
                          <Space wrap>
                            <span>{item.source || item.original_event_id || "source"}</span>
                            {item.source_category ? <Tag className="subtle-tag">{item.source_category}</Tag> : null}
                            {item.confidence ? <Tag className="subtle-tag">{Math.round(item.confidence * 100)}%</Tag> : null}
                          </Space>
                        }
                        description={item.content_preview || item.summary || ""}
                      />
                    </List.Item>
                  )}
                />
              ) : (
                <Empty description="Grounding sources will appear here." />
              )}
            </Card>
          </Col>
          <Col span={24}>
            <Card className="surface-panel related-shell" title="Related records" loading={loading}>
              {/* Structured results remain visible as supporting context even when the answer path succeeds. */}
              {results.length === 0 ? (
                <Empty description="Related records will appear here." />
              ) : (
                <List
                  className="record-list"
                  dataSource={results}
                  renderItem={(item) => (
                    <List.Item>
                      <List.Item.Meta
                        title={
                          <Space wrap>
                            <span>{item.source || item.original_event_id || "record"}</span>
                            {item.source_category ? <Tag className="subtle-tag">{item.source_category}</Tag> : null}
                            {item.timestamp ? <Tag className="subtle-tag">{item.timestamp}</Tag> : null}
                          </Space>
                        }
                        description={item.content_preview || item.summary || ""}
                      />
                    </List.Item>
                  )}
                />
              )}
            </Card>
          </Col>
        </Row>
      </Space>
    </div>
  );
}
