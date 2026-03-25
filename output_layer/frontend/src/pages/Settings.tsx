// Settings page that combines login, delivery preferences, feedback, and notification history.

import React, { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Form,
  Input,
  List,
  Row,
  Space,
  Tag,
  Typography,
} from "antd";
import {
  ApiRequestError,
  clearAuthToken,
  formatApiError,
  getCurrentUser,
  getFeedback,
  getNotifications,
  getPreferences,
  hasStoredAuthToken,
  login,
  persistAuthToken,
  saveFeedback,
  savePreferences,
} from "../services/api";

const CHANNEL_OPTIONS = [
  { label: "Web", value: "web" },
  { label: "Email", value: "email" },
  { label: "Slack", value: "slack" },
  { label: "Teams", value: "teams" },
  { label: "Mobile", value: "mobile" },
];

export default function Settings({
  refreshToken,
  websocketConnected,
}: {
  refreshToken: number;
  websocketConnected: boolean;
}) {
  const [notifications, setNotifications] = useState<Array<Record<string, any>>>([]);
  const [feedback, setFeedback] = useState<Array<Record<string, any>>>([]);
  const [savingFeedback, setSavingFeedback] = useState(false);
  const [savingPreferences, setSavingPreferences] = useState(false);
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState("");
  const [auxiliaryError, setAuxiliaryError] = useState("");
  const [preferenceLoadError, setPreferenceLoadError] = useState("");
  const [user, setUser] = useState<Record<string, any> | null>(null);
  const [preferenceSavedMessage, setPreferenceSavedMessage] = useState("");
  const [feedbackSavedMessage, setFeedbackSavedMessage] = useState("");
  const [loginForm] = Form.useForm();
  const [feedbackForm] = Form.useForm();
  const [preferenceForm] = Form.useForm();
  const hasToken = hasStoredAuthToken();

  const refreshAuxiliaryData = async () => {
    // Notifications and feedback stay visible even without a logged-in user in the default runtime mode.
    const [notificationPayload, feedbackPayload] = await Promise.allSettled([
      getNotifications(),
      getFeedback(),
    ]);
    const failures: string[] = [];
    if (notificationPayload.status === "fulfilled") {
      setNotifications(notificationPayload.value.notifications || []);
    } else {
      setNotifications([]);
      failures.push(formatApiError(notificationPayload.reason, "Unable to load notifications."));
    }
    if (feedbackPayload.status === "fulfilled") {
      setFeedback(feedbackPayload.value.feedback || []);
    } else {
      setFeedback([]);
      failures.push(formatApiError(feedbackPayload.reason, "Unable to load feedback history."));
    }
    setAuxiliaryError(failures.join(" "));
  };

  const refreshAuthenticatedData = async () => {
    // Preference editing is user-scoped, so we only load it when a stored token exists.
    if (!hasStoredAuthToken()) {
      setUser(null);
      setPreferenceLoadError("");
      preferenceForm.resetFields();
      return;
    }
    try {
      const [userPayload, preferencePayload] = await Promise.all([
        getCurrentUser(),
        getPreferences(),
      ]);
      setUser(userPayload.user || null);
      const preference = preferencePayload.preference || {};
      preferenceForm.setFieldsValue({
        email: preference.email || "",
        channels: preference.channels || ["web"],
        receive_risks: preference.receive_risks ?? true,
        receive_tasks: preference.receive_tasks ?? true,
        receive_briefings: preference.receive_briefings ?? true,
        slack_webhook_url: preference.slack_webhook_url || "",
        teams_webhook_url: preference.teams_webhook_url || "",
        mobile_endpoint: preference.mobile_endpoint || "",
      });
      setAuthError("");
      setPreferenceLoadError("");
    } catch (_error) {
      if (_error instanceof ApiRequestError && (_error.status === 401 || _error.status === 403)) {
        setUser(null);
        setAuthError("Stored token is invalid or expired. Please log in again.");
        setPreferenceLoadError("");
        preferenceForm.resetFields();
        clearAuthToken();
        return;
      }
      setUser(null);
      setPreferenceLoadError(formatApiError(_error, "Unable to load authenticated settings."));
    }
  };

  useEffect(() => {
    refreshAuxiliaryData().catch(() => undefined);
    refreshAuthenticatedData().catch(() => undefined);
  }, [refreshToken]);

  const handleLogin = async (values: Record<string, any>) => {
    // Logging in unlocks per-user delivery preferences and manual distribution actions.
    setAuthLoading(true);
    setAuthError("");
    try {
      const payload = await login(
        values.user_id || "",
        values.password || "",
        values.email || "",
      );
      persistAuthToken(payload.token);
      setUser(payload.user || null);
      loginForm.resetFields(["password"]);
      await refreshAuthenticatedData();
    } catch (_error) {
      setAuthError(formatApiError(_error, "Login failed."));
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogout = () => {
    clearAuthToken();
    setUser(null);
    setAuthError("");
    setPreferenceLoadError("");
    setPreferenceSavedMessage("");
    preferenceForm.resetFields();
  };

  const handleSavePreferences = async (values: Record<string, any>) => {
    // Preferences drive automatic channel fan-out for risks, tasks, and briefings.
    setSavingPreferences(true);
    setPreferenceSavedMessage("");
    try {
      const channels = Array.isArray(values.channels) ? values.channels : ["web"];
      const payload = await savePreferences({
        email: values.email || "",
        channels,
        receive_risks: values.receive_risks ?? true,
        receive_tasks: values.receive_tasks ?? true,
        receive_briefings: values.receive_briefings ?? true,
        slack_webhook_url: values.slack_webhook_url || "",
        teams_webhook_url: values.teams_webhook_url || "",
        mobile_endpoint: values.mobile_endpoint || "",
      });
      preferenceForm.setFieldsValue(payload.preference || values);
      setPreferenceSavedMessage("Preferences saved.");
    } catch (_error) {
      setPreferenceSavedMessage(formatApiError(_error, "Failed to save preferences."));
    } finally {
      setSavingPreferences(false);
    }
  };

  const handleSubmitFeedback = async (values: Record<string, any>) => {
    // Feedback is stored locally and forwarded downstream for reasoning/memory learning hooks.
    setSavingFeedback(true);
    setFeedbackSavedMessage("");
    try {
      await saveFeedback({
        feedback_type: values.feedback_type || "general",
        prompt: values.prompt || "",
        correction: values.correction || "",
        metadata: { page: "settings" },
      });
      feedbackForm.resetFields();
      setFeedbackSavedMessage("Feedback saved.");
      await refreshAuxiliaryData();
    } catch (_error) {
      setFeedbackSavedMessage(formatApiError(_error, "Failed to save feedback."));
    } finally {
      setSavingFeedback(false);
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Card className="surface-panel" title="Runtime status">
        <div className="section-copy" style={{ marginBottom: 18 }}>
          <span className="section-label">Workspace operations</span>
          <Typography.Title level={2} className="panel-title">
            Runtime overview
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Inspect live connectivity, delivery posture, and analyst feedback activity before changing workspace settings.
          </Typography.Paragraph>
        </div>
        <div className="settings-runtime-grid">
          <div className="runtime-tile">
            <span className="metric-label">WebSocket</span>
            <strong>{websocketConnected ? "Live" : "Offline"}</strong>
            <span className="metric-helper">{websocketConnected ? "Realtime updates flowing" : "Waiting for connection"}</span>
          </div>
          <div className="runtime-tile">
            <span className="metric-label">Notifications</span>
            <strong>{notifications.length}</strong>
            <span className="metric-helper">Recorded delivery events</span>
          </div>
          <div className="runtime-tile">
            <span className="metric-label">Feedback</span>
            <strong>{feedback.length}</strong>
            <span className="metric-helper">Analyst learning entries</span>
          </div>
          <div className="runtime-tile">
            <span className="metric-label">Auth token</span>
            <strong>{hasToken ? "Yes" : "No"}</strong>
            <span className="metric-helper">{hasToken ? "User-scoped actions unlocked" : "Login required for preference editing"}</span>
          </div>
        </div>
        {auxiliaryError ? <Alert className="soft-alert" type="warning" showIcon message={auxiliaryError} style={{ marginTop: 18 }} /> : null}
        {preferenceLoadError ? <Alert className="soft-alert" type="warning" showIcon message={preferenceLoadError} style={{ marginTop: 12 }} /> : null}
      </Card>

      <Row gutter={[18, 18]} className="settings-grid">
        <Col xs={24} lg={12}>
          <Card
            className="surface-panel form-card"
            title="Login"
            extra={
              user ? (
                <Button onClick={handleLogout} size="small">
                  Logout
                </Button>
              ) : null
            }
          >
            {authError ? (
              <Alert className="soft-alert" type="warning" showIcon message={authError} style={{ marginBottom: 16 }} />
            ) : null}
            {user ? (
              <Space direction="vertical" style={{ width: "100%" }}>
                <Typography.Text strong>{user.user_id}</Typography.Text>
                {user.email ? (
                  <Typography.Text type="secondary">{user.email}</Typography.Text>
                ) : null}
                <Typography.Text type="secondary">
                  Authenticated preference updates and manual channel actions are available for
                  this user.
                </Typography.Text>
              </Space>
            ) : (
              <Form layout="vertical" form={loginForm} onFinish={handleLogin}>
                <Form.Item
                  name="user_id"
                  label="User ID"
                  rules={[{ required: true, message: "Please enter a user ID." }]}
                >
                  <Input placeholder="analyst" />
                </Form.Item>
                <Form.Item
                  name="password"
                  label="Password"
                  rules={[{ required: true, message: "Please enter a password." }]}
                >
                  <Input.Password />
                </Form.Item>
                <Form.Item name="email" label="Email (optional)">
                  <Input placeholder="analyst@example.com" />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={authLoading}>
                  Login
                </Button>
              </Form>
            )}
          </Card>
        </Col>

        <Col xs={24} lg={12}>
          <Card className="surface-panel form-card" title="Delivery preferences">
            {preferenceLoadError ? (
              <Alert
                className="soft-alert"
                type="warning"
                showIcon
                message={preferenceLoadError}
                style={{ marginBottom: 16 }}
              />
            ) : null}
            {!user ? (
              <Alert
                className="soft-alert"
                type="info"
                showIcon
                message="Log in to edit delivery preferences and user-specific channel configuration."
                style={{ marginBottom: 16 }}
              />
            ) : null}
            {preferenceSavedMessage ? (
              <Alert
                className="soft-alert"
                type={preferenceSavedMessage.includes("Failed") ? "error" : "success"}
                showIcon
                message={preferenceSavedMessage}
                style={{ marginBottom: 16 }}
              />
            ) : null}
            <Form
              layout="vertical"
              form={preferenceForm}
              onFinish={handleSavePreferences}
              initialValues={{
                channels: ["web"],
                receive_risks: true,
                receive_tasks: true,
                receive_briefings: true,
              }}
              disabled={!user}
            >
              <Form.Item name="email" label="Notification Email">
                <Input placeholder="owner@example.com" />
              </Form.Item>
              <Form.Item name="channels" label="Channels">
                <Checkbox.Group options={CHANNEL_OPTIONS} />
              </Form.Item>
              <Form.Item name="receive_risks" valuePropName="checked">
                <Checkbox>Receive risk updates</Checkbox>
              </Form.Item>
              <Form.Item name="receive_tasks" valuePropName="checked">
                <Checkbox>Receive task updates</Checkbox>
              </Form.Item>
              <Form.Item name="receive_briefings" valuePropName="checked">
                <Checkbox>Receive briefing updates</Checkbox>
              </Form.Item>
              <Form.Item name="slack_webhook_url" label="Slack Webhook">
                <Input placeholder="https://hooks.slack.com/..." />
              </Form.Item>
              <Form.Item name="teams_webhook_url" label="Teams Webhook">
                <Input placeholder="https://outlook.office.com/webhook/..." />
              </Form.Item>
              <Form.Item name="mobile_endpoint" label="Mobile Endpoint">
                <Input placeholder="https://mobile-gateway.example.com/push" />
              </Form.Item>
              <Button type="primary" htmlType="submit" loading={savingPreferences}>
                Save Preferences
              </Button>
            </Form>
          </Card>
        </Col>
      </Row>

      <Row gutter={[18, 18]} className="settings-grid">
        <Col xs={24} lg={12}>
          <Card className="surface-panel form-card" title="Submit analyst feedback">
            {feedbackSavedMessage ? (
              <Alert
                className="soft-alert"
                type={feedbackSavedMessage.includes("Failed") ? "error" : "success"}
                showIcon
                message={feedbackSavedMessage}
                style={{ marginBottom: 16 }}
              />
            ) : null}
            <Form layout="vertical" form={feedbackForm} onFinish={handleSubmitFeedback}>
              <Form.Item name="feedback_type" label="Feedback Type">
                <Input placeholder="hallucination / missing_task / risk_misclassification" />
              </Form.Item>
              <Form.Item name="prompt" label="Prompt or Question">
                <Input.TextArea rows={3} />
              </Form.Item>
              <Form.Item name="correction" label="Correction">
                <Input.TextArea rows={4} />
              </Form.Item>
              <Button type="primary" htmlType="submit" loading={savingFeedback}>
                Save Feedback
              </Button>
            </Form>
          </Card>
        </Col>

        <Col xs={24} lg={12}>
          <Card className="surface-panel" title="Recent notifications">
            {auxiliaryError ? (
              <Alert
                className="soft-alert"
                type="warning"
                showIcon
                message={auxiliaryError}
                style={{ marginBottom: 16 }}
              />
            ) : null}
            <List
              className="notification-list"
              dataSource={notifications.slice().reverse().slice(0, 10)}
              renderItem={(item) => (
                <List.Item>
                  <Space direction="vertical" size={2} style={{ width: "100%" }}>
                    <Space wrap>
                      <Tag className="subtle-tag">{item.channel}</Tag>
                      <Tag className={`tone-tag tone-tag--${item.status === "sent" ? "sent" : item.status === "failed" ? "failed" : "pending"}`}>
                        {item.status}
                      </Tag>
                      {item.metadata?.action ? <Tag className="subtle-tag">{item.metadata.action}</Tag> : null}
                      {item.metadata?.retry ? <Tag className="subtle-tag">retry</Tag> : null}
                      {item.metadata?.auto_dispatched ? <Tag className="subtle-tag">auto</Tag> : null}
                      <span>{item.recorded_at}</span>
                    </Space>
                    <Typography.Text type="secondary">
                      {item.metadata?.recipient_summary || item.payload?.subject || "No recipient summary"}
                    </Typography.Text>
                    {item.metadata?.error ? (
                      <Typography.Text type="danger">{item.metadata.error}</Typography.Text>
                    ) : null}
                  </Space>
                </List.Item>
              )}
            />
          </Card>
        </Col>
      </Row>
    </Space>
  );
}
