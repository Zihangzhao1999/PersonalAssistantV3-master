import React, { useEffect, useMemo, useRef, useState } from "react";
import { Alert, Button, Card, Col, Form, Input, Row, Select, Space, Switch, Tag, Typography, message } from "antd";
import {
  DesktopSetupFieldStatus,
  DesktopSetupSchemaPayload,
  formatApiError,
  getDesktopSetupSchema,
  saveDesktopGoogleCredentials,
  saveDesktopSetupConfig,
  startDesktopGoogleOAuth,
} from "../services/api";

export default function DesktopSetup({ refreshToken = 0 }: { refreshToken?: number }) {
  const [schema, setSchema] = useState<DesktopSetupSchemaPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [credentialsJson, setCredentialsJson] = useState("");
  const [credentialsFileName, setCredentialsFileName] = useState("");
  const credentialsFileInputRef = useRef<HTMLInputElement | null>(null);
  const [form] = Form.useForm();

  const load = () => {
    setLoading(true);
    getDesktopSetupSchema()
      .then((payload) => {
        setSchema(payload);
        form.setFieldsValue(fieldsToFormValues(payload.fields));
      })
      .catch((error) => message.error(formatApiError(error, "Unable to load desktop setup.")))
      .finally(() => setLoading(false));
  };

  useEffect(load, [refreshToken]);

  const moduleEntries = useMemo(() => Object.entries(schema?.modules || {}), [schema]);

  const saveConfig = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      const fieldsByKey = new Map((schema?.fields || []).map((field) => [field.key, field]));
      const payload = Object.fromEntries(
        Object.entries(values).filter(([key, value]) => {
          const field = fieldsByKey.get(key);
          if (field?.secret && !String(value || "").trim()) {
            return false;
          }
          return true;
        })
      );
      await saveDesktopSetupConfig(payload);
      message.success("Desktop setup saved. Restart Skylar to apply background automation changes.");
      load();
    } catch (error) {
      if (error instanceof Error && "errorFields" in error) {
        return;
      }
      message.error(formatApiError(error, "Unable to save desktop setup."));
    } finally {
      setSaving(false);
    }
  };

  const saveCredentials = async () => {
    if (!credentialsJson.trim()) {
      message.warning("Choose a Google OAuth credentials.json file first.");
      return;
    }
    try {
      setSaving(true);
      await saveDesktopGoogleCredentials(credentialsJson);
      message.success("Google credentials saved.");
      setCredentialsJson("");
      setCredentialsFileName("");
      if (credentialsFileInputRef.current) {
        credentialsFileInputRef.current.value = "";
      }
      load();
    } catch (error) {
      message.error(formatApiError(error, "Unable to save Google credentials."));
    } finally {
      setSaving(false);
    }
  };

  const chooseCredentialsFile = () => {
    credentialsFileInputRef.current?.click();
  };

  const loadCredentialsFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    if (!file.name.toLowerCase().endsWith(".json")) {
      message.warning("Choose a .json Google OAuth credentials file.");
      event.target.value = "";
      return;
    }
    try {
      const text = await file.text();
      JSON.parse(text);
      setCredentialsJson(text);
      setCredentialsFileName(file.name);
      message.success(`${file.name} loaded. Click Save credentials.json to store it.`);
    } catch (_error) {
      message.error("Google credentials file must be valid JSON.");
      setCredentialsJson("");
      setCredentialsFileName("");
      event.target.value = "";
    }
  };

  const startOAuth = async () => {
    try {
      const payload = await startDesktopGoogleOAuth();
      window.open(payload.authorization_url, "_blank", "noopener,noreferrer");
      message.info("Complete Google authorization in the browser, then return here and refresh status.");
    } catch (error) {
      message.error(formatApiError(error, "Unable to start Google OAuth."));
    }
  };

  return (
    <Space direction="vertical" size={20} style={{ width: "100%" }}>
      <Card className="panel-card" loading={loading}>
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <div className="section-heading">
            <span className="eyebrow">First run</span>
            <Typography.Title level={2}>Skylar desktop setup</Typography.Title>
            <Typography.Paragraph>
              Configure local credentials in your user data directory. Secrets stay on this machine and are never bundled
              with the installer.
            </Typography.Paragraph>
          </div>
          {schema?.setup_complete ? (
            <Alert type="success" showIcon message="Setup is complete. Restart Skylar to launch all background automation with the saved credentials." />
          ) : (
            <Alert type="warning" showIcon message="Setup is incomplete. Fill the required fields and complete Google OAuth before relying on Gmail, Drive, Asana, and LLM features." />
          )}
          <Row gutter={[16, 16]}>
            {moduleEntries.map(([key, module]) => (
              <Col xs={24} md={6} key={key}>
                <div className="inline-row">
                  <div>
                    <strong>{key}</strong>
                    <div className="muted-text">{module.missing.length ? `Missing: ${module.missing.join(", ")}` : "Ready"}</div>
                  </div>
                  <Tag color={module.configured ? "green" : "orange"}>{module.configured ? "Ready" : "Needed"}</Tag>
                </div>
              </Col>
            ))}
          </Row>
        </Space>
      </Card>

      <Card className="panel-card" title="Google OAuth">
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <Alert
            type="info"
            showIcon
            message={`Required scopes: ${(schema?.google_scopes || []).join(", ") || "Gmail read/modify/send and Drive readonly/file"}`}
          />
          <input
            ref={credentialsFileInputRef}
            type="file"
            accept="application/json,.json"
            onChange={loadCredentialsFile}
            style={{ display: "none" }}
          />
          <Space wrap>
            <Button onClick={chooseCredentialsFile}>Choose credentials.json</Button>
            <Button onClick={saveCredentials} loading={saving} disabled={!credentialsJson.trim()}>
              Save credentials.json
            </Button>
            <Button type="primary" onClick={startOAuth} disabled={!schema?.google_credentials_configured}>
              Start Google OAuth
            </Button>
            <Button onClick={load}>Refresh status</Button>
            <Tag color={credentialsFileName ? "blue" : "default"}>{credentialsFileName || "No file selected"}</Tag>
            <Tag color={schema?.google_credentials_configured ? "green" : "orange"}>credentials.json</Tag>
            <Tag color={schema?.google_token_configured ? "green" : "orange"}>token.json</Tag>
          </Space>
        </Space>
      </Card>

      <Card className="panel-card" title="Local runtime configuration">
        <Form form={form} layout="vertical">
          <Row gutter={[16, 0]}>
            {(schema?.fields || []).map((field) => (
              <Col xs={24} md={12} key={field.key}>
                <FieldInput field={field} />
              </Col>
            ))}
          </Row>
          <Space wrap>
            <Button type="primary" onClick={saveConfig} loading={saving}>
              {saving ? "Saving..." : "Save setup"}
            </Button>
            <Button onClick={load}>Reload</Button>
          </Space>
        </Form>
      </Card>
    </Space>
  );
}

function FieldInput({ field }: { field: DesktopSetupFieldStatus }) {
  const rules =
    field.required && !(field.secret && field.configured)
      ? [{ required: true, message: `${field.label} is required` }]
      : [];
  if (field.kind === "boolean") {
    return (
      <Form.Item name={field.key} label={field.label} valuePropName="checked">
        <Switch checkedChildren="Enabled" unCheckedChildren="Disabled" />
      </Form.Item>
    );
  }
  if (field.secret) {
    return <SecretFieldInput field={field} rules={rules} />;
  }
  if (field.kind === "textarea") {
    return (
      <Form.Item name={field.key} label={`${field.label}${field.required ? " *" : ""}`} rules={rules}>
        <Input.TextArea rows={4} placeholder={field.label} />
      </Form.Item>
    );
  }
  if (field.kind === "number") {
    return (
      <Form.Item name={field.key} label={`${field.label}${field.required ? " *" : ""}`} rules={rules}>
        <Input type="number" min={1} placeholder={field.label} />
      </Form.Item>
    );
  }
  if (field.kind === "select") {
    const currentValue = String(field.value || "");
    const options = [...(field.options || [])];
    if (currentValue && !options.some((option) => option.value === currentValue)) {
      options.unshift({ label: `Current value: ${currentValue}`, value: currentValue });
    }
    return (
      <Form.Item name={field.key} label={`${field.label}${field.required ? " *" : ""}`} rules={rules}>
        <Select showSearch optionFilterProp="label" options={options} placeholder={field.label} />
      </Form.Item>
    );
  }
  return (
    <Form.Item name={field.key} label={`${field.label}${field.required ? " *" : ""}`} rules={rules}>
      <Input placeholder={field.label} />
    </Form.Item>
  );
}

function SecretFieldInput({
  field,
  rules,
}: {
  field: DesktopSetupFieldStatus;
  rules: { required: boolean; message: string }[];
}) {
  const [visible, setVisible] = useState(false);
  return (
    <Form.Item
      name={field.key}
      label={`${field.label}${field.required ? " *" : ""}`}
      rules={rules}
    >
      <Input
        type={visible ? "text" : "password"}
        autoComplete="off"
        placeholder={field.label}
        suffix={
          <Button
            type="link"
            size="small"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => setVisible((current) => !current)}
          >
            {visible ? "Hide" : "Show"}
          </Button>
        }
      />
    </Form.Item>
  );
}

function fieldsToFormValues(fields: DesktopSetupFieldStatus[]) {
  return Object.fromEntries(
    fields.map((field) => {
      if (field.kind === "boolean") {
        return [field.key, String(field.value).toLowerCase() === "true"];
      }
      return [field.key, field.value || ""];
    })
  );
}
