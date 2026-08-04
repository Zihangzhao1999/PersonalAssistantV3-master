import React from "react";
import {
  Alert,
  Button,
  Card,
  Collapse,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  addExecutiveToGroup,
  createExecutiveGroup,
  deleteExecutiveGroup,
  deleteExecutiveSummary,
  Executive,
  ExecutiveGroupSummary,
  ExecutiveSummary,
  formatApiError,
  getExecutiveGroups,
  getExecutiveSummaries,
  getExecutives,
  hideExecutive,
  removeExecutiveFromGroup,
  syncExecutivesFromGmail,
  updateExecutive,
  updateExecutiveGroup,
} from "../services/api";

type GroupFormState = {
  id?: string;
  name: string;
  description: string;
};

function formatDate(value: string) {
  if (!value) {
    return "-";
  }
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function normalizeGroupName(value: string) {
  return value.trim().toLocaleLowerCase();
}

function buildGmailComposeUrl(email: string) {
  return `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(email.trim())}`;
}

function buildSavedMemorySummary(executive: Executive, weeklySummary?: ExecutiveSummary) {
  const groups = executive.groups.length
    ? executive.groups.map((group) => group.name).join(", ")
    : "Ungrouped";
  const companyContext = executive.company || executive.domain || "No company/domain saved yet";
  const notes = executive.notes?.trim() || "No manual notes saved yet.";

  return [
    `Contact: ${executive.name || "(unknown)"}`,
    `Email: ${executive.email || "No email saved"}`,
    `Company/domain: ${companyContext}`,
    `Groups: ${groups}`,
    `Last Gmail signal: ${formatDate(executive.lastSeenAt)}`,
    "",
    "Saved notes:",
    notes,
    "",
    "Weekly summary:",
    weeklySummary?.summary || "No weekly summary has been generated yet.",
  ].join("\n");
}

export default function ExecutiveMemory({ refreshToken }: { refreshToken: number }) {
  const [executives, setExecutives] = React.useState<Executive[]>([]);
  const [groups, setGroups] = React.useState<ExecutiveGroupSummary[]>([]);
  const [summaries, setSummaries] = React.useState<ExecutiveSummary[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [loadingSummaries, setLoadingSummaries] = React.useState(false);
  const [syncing, setSyncing] = React.useState(false);
  const [error, setError] = React.useState("");
  const [summaryError, setSummaryError] = React.useState("");
  const [search, setSearch] = React.useState("");
  const [groupFilter, setGroupFilter] = React.useState<string | undefined>();
  const [notesExecutive, setNotesExecutive] = React.useState<Executive | null>(null);
  const [notesDraft, setNotesDraft] = React.useState("");
  const [savingNotes, setSavingNotes] = React.useState(false);
  const [groupModalOpen, setGroupModalOpen] = React.useState(false);
  const [groupForm, setGroupForm] = React.useState<GroupFormState>({ name: "", description: "" });
  const [savingGroup, setSavingGroup] = React.useState(false);
  const [memoryExecutive, setMemoryExecutive] = React.useState<Executive | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    try {
      const [executivePayload, groupPayload] = await Promise.all([
        getExecutives({ search, groupId: groupFilter }),
        getExecutiveGroups(),
      ]);
      setExecutives(executivePayload.executives);
      setGroups(groupPayload.groups);
      setError("");
    } catch (requestError) {
      setError(formatApiError(requestError, "Executive memory is unavailable."));
    } finally {
      setLoading(false);
    }
  }, [groupFilter, search]);

  const loadSummaries = React.useCallback(async () => {
    setLoadingSummaries(true);
    try {
      const payload = await getExecutiveSummaries();
      setSummaries(payload.summaries);
      setSummaryError("");
    } catch (requestError) {
      setSummaryError(formatApiError(requestError, "Unable to load contact summaries."));
    } finally {
      setLoadingSummaries(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
    void loadSummaries();
  }, [loadData, loadSummaries, refreshToken]);

  const summariesByExecutiveId = React.useMemo(() => {
    return new Map(summaries.map((summary) => [summary.executiveId, summary]));
  }, [summaries]);

  const onSync = async () => {
    setSyncing(true);
    try {
      const result = await syncExecutivesFromGmail();
      message.success(
        `Gmail sync scanned ${result.scanned}, extracted ${result.extracted} contacts, created ${result.created}.`
      );
      if (result.errors?.length) {
        message.warning(`Sync completed with ${result.errors.length} warning(s).`);
      }
      await loadData();
      await loadSummaries();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to sync executives from Gmail."));
    } finally {
      setSyncing(false);
    }
  };

  const openNotes = (executive: Executive) => {
    setNotesExecutive(executive);
    setNotesDraft(executive.notes || "");
  };

  const saveNotes = async () => {
    if (!notesExecutive) {
      return;
    }
    setSavingNotes(true);
    try {
      await updateExecutive(notesExecutive.id, { notes: notesDraft });
      message.success("Executive notes saved.");
      setNotesExecutive(null);
      await loadData();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to save executive notes."));
    } finally {
      setSavingNotes(false);
    }
  };

  const openGroupModal = (group?: ExecutiveGroupSummary) => {
    setGroupForm({
      id: group?.id,
      name: group?.name || "",
      description: group?.description || "",
    });
    setGroupModalOpen(true);
  };

  const saveGroup = async () => {
    const groupName = groupForm.name.trim();
    if (!groupName) {
      message.warning("Group name is required.");
      return;
    }
    const normalizedName = normalizeGroupName(groupName);
    const duplicateGroup = groups.find(
      (group) => group.id !== groupForm.id && normalizeGroupName(group.name) === normalizedName
    );
    if (duplicateGroup) {
      message.error("Group name already exists.");
      return;
    }
    setSavingGroup(true);
    try {
      if (groupForm.id) {
        await updateExecutiveGroup(groupForm.id, {
          name: groupName,
          description: groupForm.description,
        });
        message.success("Group updated.");
      } else {
        await createExecutiveGroup(groupName, groupForm.description);
        message.success("Group created.");
      }
      setGroupModalOpen(false);
      await loadData();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to save the group."));
    } finally {
      setSavingGroup(false);
    }
  };

  const addToGroup = async (executiveId: string, groupId: string) => {
    try {
      await addExecutiveToGroup(groupId, executiveId);
      message.success("Executive added to group.");
      await loadData();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to add executive to group."));
    }
  };

  const removeFromGroup = async (groupId: string, executiveId: string) => {
    try {
      await removeExecutiveFromGroup(groupId, executiveId);
      message.success("Executive removed from group.");
      await loadData();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to remove executive from group."));
    }
  };

  const deleteContact = async (executive: Executive) => {
    try {
      await hideExecutive(executive.id);
      message.success("Contact deleted from memory.");
      if (memoryExecutive?.id === executive.id) {
        setMemoryExecutive(null);
      }
      await loadData();
      await loadSummaries();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to delete contact."));
    }
  };

  const deleteSummary = async (summary: ExecutiveSummary) => {
    try {
      await deleteExecutiveSummary(summary.id);
      message.success("Summary deleted.");
      await loadSummaries();
    } catch (requestError) {
      message.error(formatApiError(requestError, "Unable to delete summary."));
    }
  };

  const columns = [
    {
      title: "Name",
      dataIndex: "name",
      key: "name",
      render: (_: string, executive: Executive) => (
        <Space direction="vertical" size={4}>
          <Typography.Text strong>{executive.name || "(unknown)"}</Typography.Text>
          {executive.email ? (
            <Typography.Text type="secondary">{executive.email}</Typography.Text>
          ) : (
            <Typography.Text type="secondary">No email</Typography.Text>
          )}
          <Popconfirm
            title="Delete this contact?"
            description="The contact is hidden from Contact Memory. Gmail messages are not deleted."
            okText="Delete"
            okButtonProps={{ danger: true }}
            onConfirm={() => void deleteContact(executive)}
          >
            <Button size="small" danger>
              Delete contact
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
    {
      title: "Groups",
      key: "groups",
      render: (_: string, executive: Executive) => {
        const assignedGroupIds = new Set(executive.groups.map((group) => group.id));
        const availableGroups = groups.filter((group) => !assignedGroupIds.has(group.id));
        return (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            <Space wrap>
              {executive.groups.length ? (
                executive.groups.map((group) => (
                  <Tag key={group.id} color={group.group_type === "domain" ? "blue" : "purple"}>
                    {group.name}
                  </Tag>
                ))
              ) : (
                <Typography.Text type="secondary">Ungrouped</Typography.Text>
              )}
            </Space>
            {availableGroups.length ? (
              <Select
                size="small"
                placeholder="Add group"
                style={{ minWidth: 180 }}
                options={availableGroups.map((group) => ({
                  label: `${group.name} (${group.group_type})`,
                  value: group.id,
                }))}
                onSelect={(groupId) => void addToGroup(executive.id, groupId)}
                value={undefined}
              />
            ) : null}
          </Space>
        );
      },
    },
    {
      title: "Gmail",
      dataIndex: "email",
      key: "email",
      render: (value: string) => {
        const email = (value || "").trim();
        if (!email) {
          return <Typography.Text type="secondary">No email</Typography.Text>;
        }
        return (
          <Button
            size="small"
            href={buildGmailComposeUrl(email)}
            target="_blank"
            rel="noreferrer"
          >
            Send email
          </Button>
        );
      },
    },
    {
      title: "WeChat",
      key: "wechat",
      render: () => (
        <Button size="small" disabled title="WeChat linking is reserved for a future integration.">
          Link WeChat
        </Button>
      ),
    },
    {
      title: "Detail",
      key: "detail",
      render: (_: string, executive: Executive) => (
        <Button size="small" onClick={() => setMemoryExecutive(executive)}>
          See Saved Memory with this person
        </Button>
      ),
    },
  ];

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Gmail-sourced relationship memory</span>
          <Typography.Title level={2} className="panel-title">
            Contact Memory
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Extract replyable contacts from recent Primary Gmail, enrich executive titles when detected, auto-group by company domain, and keep manual relationship groups under your control. Default sync scans the latest 100 Primary emails and skips no-reply or notification senders.
          </Typography.Paragraph>
        </div>
        <Space wrap>
          <Button onClick={() => openGroupModal()}>Create group</Button>
          <Button type="primary" onClick={() => void onSync()} loading={syncing}>
            Create Contact
          </Button>
        </Space>
      </div>

      {error ? (
        <Card className="surface-panel empty-card">
          <Alert type="error" showIcon message="Executive memory is unavailable" description={error} />
        </Card>
      ) : null}

      <Card className="surface-panel">
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Space wrap>
            <Input.Search
              allowClear
              placeholder="Search name, email, company, domain, or title"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              style={{ minWidth: 320 }}
            />
            <Select
              allowClear
              placeholder="Filter by group"
              style={{ minWidth: 240 }}
              value={groupFilter}
              onChange={setGroupFilter}
              options={groups.map((group) => ({ label: `${group.name} (${group.member_count})`, value: group.id }))}
            />
          </Space>
          <Table
            rowKey="id"
            loading={loading}
            columns={columns}
            dataSource={executives}
            pagination={{ pageSize: 8 }}
            locale={{ emptyText: <Empty description="No Gmail contacts have been extracted yet. Click Create Contact to begin." /> }}
          />
        </Space>
      </Card>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))", gap: 16 }}>
        <Card className="surface-panel" title="Groups">
          {groups.length ? (
            <Collapse
              items={groups.map((group) => ({
                key: group.id,
                label: (
                  <Space wrap>
                    <Typography.Text strong>{group.name}</Typography.Text>
                    <Button
                      size="small"
                      onClick={(event) => {
                        event.stopPropagation();
                        openGroupModal(group);
                      }}
                    >
                      Edit group
                    </Button>
                    <Popconfirm
                      title="Delete this group?"
                      description="Executives remain in memory; only the group is removed."
                      onConfirm={async () => {
                        try {
                          await deleteExecutiveGroup(group.id);
                          message.success("Group deleted.");
                          await loadData();
                        } catch (requestError) {
                          message.error(formatApiError(requestError, "Unable to delete group."));
                        }
                      }}
                    >
                      <Button size="small" danger onClick={(event) => event.stopPropagation()}>
                        Delete group
                      </Button>
                    </Popconfirm>
                    <Tag color={group.group_type === "domain" ? "blue" : "purple"}>{group.group_type}</Tag>
                    <Typography.Text type="secondary">{group.member_count} member(s)</Typography.Text>
                    {group.suppressed_member_count ? (
                      <Tag color="orange">{group.suppressed_member_count} auto re-add blocked</Tag>
                    ) : null}
                  </Space>
                ),
                children: (
                  <Space direction="vertical" size={12} style={{ width: "100%" }}>
                    {group.members.length ? (
                      <Space direction="vertical" size={8} style={{ width: "100%" }}>
                        {group.members.map((member) => (
                          <div key={member.id} className="inline-row">
                            <Space size={12} wrap>
                              <Typography.Text strong>{member.name || member.email || "(unknown)"}</Typography.Text>
                              <Typography.Text type="secondary">{member.email || "No email"}</Typography.Text>
                            </Space>
                            <Button size="small" onClick={() => void removeFromGroup(group.id, member.id)}>
                              Remove
                            </Button>
                          </div>
                        ))}
                      </Space>
                    ) : (
                      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No members in this group." />
                    )}
                  </Space>
                ),
              }))}
            />
          ) : (
            <Empty description="No groups yet. Domain groups appear after Gmail sync, or you can create a manual group." />
          )}
        </Card>

        <Card className="surface-panel" title="Summary" loading={loadingSummaries}>
          <Space direction="vertical" size={14} style={{ width: "100%" }}>
            <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
              Weekly contact memory summaries currently use Gmail email signals only.
            </Typography.Paragraph>
            {summaryError ? <Alert type="warning" showIcon message="Summary unavailable" description={summaryError} /> : null}
            {summaries.length ? (
              <Space direction="vertical" size={12} style={{ width: "100%" }}>
                {summaries.map((summary) => (
                  <Card key={summary.id} size="small">
                    <Space direction="vertical" size={8} style={{ width: "100%" }}>
                      <Space wrap style={{ width: "100%", justifyContent: "space-between" }}>
                        <Space wrap>
                          <Typography.Text strong>{summary.name || summary.email || "(unknown)"}</Typography.Text>
                          <Tag>{summary.model}</Tag>
                          {summary.sourceTypes.map((sourceType) => (
                            <Tag key={sourceType} color={sourceType === "gmail" ? "green" : "default"}>
                              {sourceType}
                            </Tag>
                          ))}
                        </Space>
                        <Popconfirm
                          title="Delete this summary?"
                          description="The current weekly summary is hidden until the next weekly refresh window."
                          okText="Delete"
                          okButtonProps={{ danger: true }}
                          onConfirm={() => void deleteSummary(summary)}
                        >
                          <Button size="small" danger>
                            Delete summary
                          </Button>
                        </Popconfirm>
                      </Space>
                      <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>
                        {summary.summary}
                      </Typography.Paragraph>
                      <Typography.Text type="secondary">
                        Generated {formatDate(summary.generatedAt)} · Next weekly refresh {formatDate(summary.nextRefreshAt)}
                      </Typography.Text>
                    </Space>
                  </Card>
                ))}
              </Space>
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No contact summaries yet." />
            )}
          </Space>
        </Card>
      </div>

      <Modal
        title={
          memoryExecutive
            ? `Saved Memory with ${memoryExecutive.name || memoryExecutive.email || "this person"}`
            : "Saved Memory"
        }
        open={Boolean(memoryExecutive)}
        onCancel={() => setMemoryExecutive(null)}
        footer={[
          <Button
            key="edit-notes"
            onClick={() => {
              if (memoryExecutive) {
                openNotes(memoryExecutive);
                setMemoryExecutive(null);
              }
            }}
          >
            Edit notes
          </Button>,
          <Button key="close" type="primary" onClick={() => setMemoryExecutive(null)}>
            Close
          </Button>,
        ]}
      >
        {memoryExecutive ? (
          <Space direction="vertical" size={12} style={{ width: "100%" }}>
            <Alert
              type="info"
              showIcon
              message="Gmail memory summary"
              description="This view summarizes saved Gmail signals for this contact. Manual notes remain available below for your own context."
            />
            <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>
              {buildSavedMemorySummary(memoryExecutive, summariesByExecutiveId.get(memoryExecutive.id))}
            </Typography.Paragraph>
          </Space>
        ) : null}
      </Modal>

      <Modal
        title={notesExecutive ? `Notes for ${notesExecutive.name || notesExecutive.email}` : "Executive notes"}
        open={Boolean(notesExecutive)}
        onCancel={() => setNotesExecutive(null)}
        onOk={() => void saveNotes()}
        confirmLoading={savingNotes}
        okText="Save notes"
      >
        <Input.TextArea
          autoSize={{ minRows: 6, maxRows: 12 }}
          value={notesDraft}
          onChange={(event) => setNotesDraft(event.target.value)}
          placeholder="Add private relationship notes, context, or follow-up reminders."
        />
      </Modal>

      <Modal
        title={groupForm.id ? "Edit group" : "Create group"}
        open={groupModalOpen}
        onCancel={() => setGroupModalOpen(false)}
        onOk={() => void saveGroup()}
        confirmLoading={savingGroup}
        okText={groupForm.id ? "Save group" : "Create group"}
      >
        <Form layout="vertical">
          <Form.Item label="Name" required>
            <Input value={groupForm.name} onChange={(event) => setGroupForm((state) => ({ ...state, name: event.target.value }))} />
          </Form.Item>
          <Form.Item label="Description">
            <Input.TextArea
              autoSize={{ minRows: 3, maxRows: 6 }}
              value={groupForm.description}
              onChange={(event) => setGroupForm((state) => ({ ...state, description: event.target.value }))}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
