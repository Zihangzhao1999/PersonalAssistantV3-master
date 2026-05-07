# Skylar 新部署用户操作配置手册

本文面向首次安装 Skylar 桌面版的用户。你不需要 clone 代码、打开终端或手工编辑 `.env` 文件；安装后通过 Skylar 左侧导航里的 `Setup` 页面完成配置即可。

## 1. 安装并首次打开

1. Windows 用户下载并运行 `Skylar-<version>-Setup.exe`。
2. macOS 用户下载 `Skylar-<version>.dmg`，拖入 Applications 后打开 `Skylar`。
3. 首次打开后，进入左侧导航的 `Setup` 页面。
4. 如果页面提示 setup incomplete，这是正常的，说明还需要完成 Google OAuth、Asana、Drive 和 LLM 配置。

## 2. 准备 Google OAuth credentials.json

Skylar 需要使用 Gmail 和 Google Drive API，因此你需要准备 Google OAuth 客户端文件 `credentials.json`。

Google 授权需要包含以下权限：

- `https://www.googleapis.com/auth/gmail.readonly`
- `https://www.googleapis.com/auth/gmail.modify`
- `https://www.googleapis.com/auth/gmail.send`
- `https://www.googleapis.com/auth/drive.readonly`
- `https://www.googleapis.com/auth/drive.file`

在 `Setup` 页面中：

1. 点击 `Choose credentials.json`，选择你的 Google OAuth `credentials.json` 文件。
2. 点击 `Save credentials.json`。
3. 点击 `Start Google OAuth`。
4. 在打开的浏览器页面中登录 Google 账号并授权。
5. 授权完成后回到 Skylar，点击 `Refresh status`。
6. 确认 `credentials.json` 和 `token.json` 标签都变为绿色。

如果 OAuth 失败，重新上传 `credentials.json`，再重新点击 `Start Google OAuth` 授权。

## 3. 填写本地运行配置

在 `Local runtime configuration` 区域填写这些关键字段：

- `Asana personal access token`：Asana PAT，用于读取或写入 Asana。
- `Gmail to Asana project name`：Gmail 自动任务写入的 Asana 项目名，例如 `Skylar Test`。
- `Asana request timeout seconds`：Asana 请求超时时间，默认 `30`。
- `LLM API Key`：DashScope API Key。
- `LLM Model`：DashScope 模型，默认 `qwen-plus`，也可选择 `qwen-turbo` 或 `qwen-max`。
- `Google Drive folder name`：Skylar 生成或匹配文档时使用的 Google Drive 文件夹名称。
- `Executive Memory Gmail max results`：Executive Memory 每次扫描的 Gmail 数量上限，默认 `100`。
- `RSS feed URLs`：RSS 地址，可填多个；每行一个或用逗号分隔。
- `RSS request timeout seconds`：RSS 请求超时时间，默认 `15`。

不要在手册或截图中分享真实的 token、API Key 或 `credentials.json` 内容。

## 4. 选择 Gmail 查询范围

Setup 页面中的 Gmail query 字段使用下拉框。

这些功能可选：

- `Gmail input query`
- `Gmail to Asana query`
- `Mail Reply query`
- `Document Generate query`

可选值：

- `in:inbox category:primary is:unread`：只扫描 Primary 收件箱里的未读邮件。
- `in:inbox is:unread`：扫描所有收件箱未读邮件，不限 Primary 分类。

`Executive Memory Gmail query` 可选：

- `in:inbox category:primary`：扫描 Primary 收件箱邮件。
- `in:inbox`：扫描所有收件箱邮件。

建议首次部署时优先使用 Primary 相关选项，避免系统邮件、营销邮件和通知邮件进入自动化流程。

## 5. 打开需要的自动化

Setup 页面底部有三个自动化开关：

- `Enable Gmail to Asana automation`：开启后，Skylar 会定时读取符合条件的 Gmail 未读邮件，并为重要需求或会议创建 Asana task。
- `Enable Mail Reply drafts`：开启后，Skylar 会为未读 Gmail 生成本地回复草稿；用户确认后才会发送。
- `Enable Gmail document drafts`：开启后，Skylar 会结合 Gmail 需求和 Drive 中的资料生成文档草稿。

这些开关只控制后台 worker 是否运行。保存后建议重启 Skylar，让后台 worker 使用最新配置。

## 6. 保存配置并重启生效

1. 填完配置后点击 `Save setup`。
2. `Save setup` 只保存配置，不会立即抓取 Gmail、Drive、Asana 或 RSS 数据。
3. 修改 API Key、项目名、Drive 文件夹、query 或自动化开关后，建议退出并重新打开 Skylar。
4. 重新打开后，Skylar 会按保存的配置启动后台服务和 worker。

升级 Skylar 时，正常不需要重新配置。用户配置、Google token、SQLite 数据库和日志都会保留在本机用户数据目录中。

## 7. 功能验收

配置完成并重启后，可以按页面检查功能。

- `Tasks`：依赖 Google OAuth、Asana PAT、`Gmail to Asana project name`、Gmail to Asana automation 开关，以及符合 query 的未读邮件。
- `Mail Reply`：依赖 Google OAuth、Mail Reply drafts 开关，以及符合 query 的可回复未读邮件。
- `Doc Drafts`：依赖 Google OAuth、Drive 权限、`Google Drive folder name`、`LLM API Key`、Document Generate 开关，以及符合 query 的文档需求邮件。
- `Executive Memory`：依赖 Google OAuth、Executive Memory Gmail query 和 max results；页面可以手动点击 `Sync Gmail`。
- `Briefings`、`Risks`、`Knowledge Q&A`：依赖已同步的数据、Memory 服务和 LLM 配置。

如果页面暂时没有数据，不一定是错误。请先确认 Gmail 中是否存在符合 query 的邮件，以及对应自动化开关是否已经开启并在重启后生效。

## 8. 数据与安全

Skylar 桌面版会把用户数据保存在本机用户目录，不写入安装目录，也不会打包进安装包。

- Windows：`%LOCALAPPDATA%\Skylar`
- macOS：`~/Library/Application Support/Skylar`

通常会保存在这里：

- 本地 setup 配置
- Google OAuth token
- SQLite 数据库
- 运行日志
- 自动化状态

安装包不包含你的 Gmail token、Asana PAT、DashScope API Key 或本地数据。升级应用时只替换程序代码，不会删除这些用户数据。

## 9. 常见问题

### Google OAuth 失败

重新选择并保存 `credentials.json`，再点击 `Start Google OAuth`。如果仍失败，确认 Google OAuth 客户端和授权账号可用，并且权限包含 Gmail read/modify/send 与 Drive readonly/file。

### Tasks 没有数据

检查：

- Gmail 中是否有符合 `Gmail to Asana query` 的未读邮件。
- `Enable Gmail to Asana automation` 是否开启。
- `Asana personal access token` 是否有效。
- `Gmail to Asana project name` 是否是当前 PAT 可访问的 Asana 项目。
- 保存后是否已重启 Skylar。

### Mail Reply 没有草稿

检查：

- Gmail 中是否有符合 `Mail Reply query` 的未读邮件。
- 发件人是否可回复；`no-reply`、通知、退信类邮件会被跳过。
- `Enable Mail Reply drafts` 是否开启。
- 保存后是否已重启 Skylar。

### Doc Drafts 没有文档草稿

检查：

- Gmail 中是否有符合 `Document Generate query` 的未读需求邮件。
- Google Drive 文件夹名称是否正确。
- Google token 是否包含 Drive 权限。
- `LLM API Key` 是否有效，`LLM Model` 是否已选择。
- `Enable Gmail document drafts` 是否开启。
- 保存后是否已重启 Skylar。

### Executive Memory 联系人少

检查：

- `Executive Memory Gmail query` 是否只限制在 Primary。
- `Executive Memory Gmail max results` 是否太小。
- Gmail 发件人是否为可识别、可回复联系人；系统通知和 no-reply 邮件会被过滤。

### 升级后是否需要重新配置

正常不需要。Skylar 的用户数据保存在本机用户数据目录中，升级只替换应用代码，不会删除 Setup 配置、Google token、SQLite 数据库和日志。
