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
  Executive,
  ExecutiveGroupSummary,
  formatApiError,
  getExecutiveGroups,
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

function confidenceColor(confidence: number) {
  if (confidence >= 0.8) {
    return "green";
  }
  if (confidence >= 0.6) {
    return "gold";
  }
  return "default";
}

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

export default function ExecutiveMemory({ refreshToken }: { refreshToken: number }) {
  const [executives, setExecutives] = React.useState<Executive[]>([]);
  const [groups, setGroups] = React.useState<ExecutiveGroupSummary[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [syncing, setSyncing] = React.useState(false);
  const [error, setError] = React.useState("");
  const [search, setSearch] = React.useState("");
  const [groupFilter, setGroupFilter] = React.useState<string | undefined>();
  const [notesExecutive, setNotesExecutive] = React.useState<Executive | null>(null);
  const [notesDraft, setNotesDraft] = React.useState("");
  const [savingNotes, setSavingNotes] = React.useState(false);
  const [groupModalOpen, setGroupModalOpen] = React.useState(false);
  const [groupForm, setGroupForm] = React.useState<GroupFormState>({ name: "", description: "" });
  const [savingGroup, setSavingGroup] = React.useState(false);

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

  React.useEffect(() => {
    void loadData();
  }, [loadData, refreshToken]);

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

  const columns = [
    {
      title: "Name",
      dataIndex: "name",
      key: "name",
      render: (_: string, executive: Executive) => (
        <Space direction="vertical" size={0}>
          <Typography.Text strong>{executive.name || "(unknown)"}</Typography.Text>
          <Typography.Text type="secondary">{executive.email || "No email"}</Typography.Text>
        </Space>
      ),
    },
    {
      title: "Title",
      dataIndex: "title",
      key: "title",
      render: (value: string) => value || "-",
    },
    {
      title: "Company",
      key: "company",
      render: (_: string, executive: Executive) => executive.company || executive.domain || "-",
    },
    {
      title: "Groups",
      key: "groups",
      render: (_: string, executive: Executive) => (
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
      ),
    },
    {
      title: "Confidence",
      dataIndex: "confidence",
      key: "confidence",
      render: (value: number) => <Tag color={confidenceColor(value)}>{Math.round((value || 0) * 100)}%</Tag>,
    },
    {
      title: "Last seen",
      dataIndex: "lastSeenAt",
      key: "lastSeenAt",
      render: formatDate,
    },
    {
      title: "Actions",
      key: "actions",
      render: (_: string, executive: Executive) => {
        const assignedGroupIds = new Set(executive.groups.map((group) => group.id));
        const availableGroups = groups.filter((group) => !assignedGroupIds.has(group.id));
        return (
          <Space direction="vertical" size={8}>
            <Space wrap>
              <Button size="small" onClick={() => openNotes(executive)}>
                Notes
              </Button>
              <Popconfirm
                title="Hide this executive?"
                description="This removes the executive from the memory view without touching Gmail."
                onConfirm={async () => {
                  try {
                    await hideExecutive(executive.id);
                    message.success("Executive hidden.");
                    await loadData();
                  } catch (requestError) {
                    message.error(formatApiError(requestError, "Unable to hide executive."));
                  }
                }}
              >
                <Button size="small" danger>
                  Hide
                </Button>
              </Popconfirm>
            </Space>
            {availableGroups.length ? (
              <Select
                size="small"
                placeholder="Add to group"
                style={{ minWidth: 220 }}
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
  ];

  return (
    <div className="section-stack">
      <div className="section-header">
        <div className="section-copy">
          <span className="section-label">Gmail-sourced relationship memory</span>
          <Typography.Title level={2} className="panel-title">
            Gmail contacts & executive memory
          </Typography.Title>
          <Typography.Paragraph className="panel-subtitle">
            Extract replyable contacts from recent Primary Gmail, enrich executive titles when detected, auto-group by company domain, and keep manual relationship groups under your control. Default sync scans the latest 100 Primary emails and skips no-reply or notification senders.
          </Typography.Paragraph>
        </div>
        <Space wrap>
          <Button onClick={() => openGroupModal()}>Create group</Button>
          <Button type="primary" onClick={() => void onSync()} loading={syncing}>
            Sync Gmail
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
            locale={{ emptyText: <Empty description="No Gmail contacts have been extracted yet. Click Sync Gmail to begin." /> }}
          />
        </Space>
      </Card>

      <Card className="surface-panel" title="Groups">
        {groups.length ? (
          <Collapse
            items={groups.map((group) => ({
              key: group.id,
              label: (
                <Space wrap>
                  <Typography.Text strong>{group.name}</Typography.Text>
                  <Tag color={group.group_type === "domain" ? "blue" : "purple"}>{group.group_type}</Tag>
                  <Typography.Text type="secondary">{group.member_count} member(s)</Typography.Text>
                  {group.suppressed_member_count ? (
                    <Tag color="orange">{group.suppressed_member_count} auto re-add blocked</Tag>
                  ) : null}
                </Space>
              ),
              children: (
                <Space direction="vertical" size={12} style={{ width: "100%" }}>
                  {group.description ? <Typography.Paragraph>{group.description}</Typography.Paragraph> : null}
                  <Space wrap>
                    <Button size="small" onClick={() => openGroupModal(group)}>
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
                      <Button size="small" danger>
                        Delete group
                      </Button>
                    </Popconfirm>
                  </Space>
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
