# Document Generate 功能设计

## 概述

Gmail Auto-Document Generate 是 Skylar 的一个新自动化功能：每 30 分钟读取未读 Gmail 邮件，识别客户需求，从 Google Drive 匹配相关产品文档，生成完整的解决方案文档草稿供用户确认，确认后再推送到 Google Drive。

## 核心流程

```
[Gmail 未读邮件]
    → [GmailAutoDocWorker 识别客户需求]
    → [Google Drive 匹配相关产品文档]
    → [生成完整解决方案文档草稿]
    → [UI 待确认列表 + 预览]
    → [用户确认]
    → [创建 Google Drive 文档]
    → [返回 Drive 链接]
```

## 架构组件

### 1. GmailAutoDocWorker

- **位置**: `reasoning_layer/automation/gmail_auto_doc_worker.py`
- **职责**:
  - 每 30 分钟轮询一次未读 Gmail 邮件
  - 复用现有的 `GmailConnector` 读取邮件
  - 识别客户需求邮件（基于 `important_customer_requirement` 分类）
  - 从 Google Drive 匹配最相关的产品文档
  - 使用 Qwen LLM 生成完整的解决方案文档
- **配置项**:
  - `GMAIL_AUTO_DOC_ENABLED` (bool, 默认 false)
  - `GMAIL_AUTO_DOC_INTERVAL_MINUTES` (int, 默认 30)
  - `GMAIL_AUTO_DOC_QUERY` (str, 默认 `in:inbox category:primary is:unread`)
  - `GMAIL_AUTO_DOC_MAX_RESULTS` (int, 默认 10)
  - `GMAIL_AUTO_DOC_DRAFT_FOLDER_ID` (str) - Drive 中存放正式文档的文件夹 ID

### 2. 文档匹配逻辑

- 复用 `GoogleDriveConnector` 读取 Drive 产品文档内容
- 基于邮件内容（客户需求关键词）与产品文档的语义相似度匹配
- 提取最相关的 1-3 个产品文档作为参考
- 匹配结果包含: `file_id`, `file_name`, `web_view_link`, `relevance_score`

### 3. 文档生成

- 使用 Qwen LLM 基于以下输入生成文档:
  - 邮件内容（发件人、主题、需求描述）
  - 匹配的产品文档内容
- **生成文档结构**:
  ```
  # 客户需求解决方案

  ## 需求摘要
  [客户需求概述]

  ## 相关产品
  [匹配的产品文档列表及链接]

  ## 解决方案
  [基于产品文档生成的解决方案]

  ## 报价建议（可选）
  [如有定价信息则包含]

  ---
  原始邮件: [发件人] [时间]
  参考文档: [Drive 链接列表]
  ```
- 文档以 Google Docs 格式生成

### 4. 草稿存储

- **仅存于内存**，不写文件、不写数据库
- 每个草稿数据结构:
  ```python
  {
      "id": str(uuid4),
      "email_ref": {
          "message_id": str,
          "sender": str,
          "subject": str,
          "timestamp": str
      },
      "matched_docs": [
          {"file_id": str, "file_name": str, "web_view_link": str, "relevance_score": float}
      ],
      "generated_content": str,  # Markdown 格式
      "created_at": str (ISO8601)
  }
  ```
- Worker 进程内存中维护当前待确认列表

### 5. 后端 API

- **位置**: `output_layer/api/doc_drafts.py` 或在现有 API 扩展

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/api/doc-drafts` | 获取当前待确认的文档草稿列表 |
| GET | `/api/doc-drafts/:id` | 获取指定草稿的完整内容 |
| POST | `/api/doc-drafts/:id/confirm` | 确认并推送到 Google Drive |
| POST | `/api/doc-drafts/:id/reject` | 拒绝/忽略该草稿 |

- `POST /api/doc-drafts/:id/confirm` 响应:
  ```json
  {
      "success": true,
      "drive_file_id": str,
      "drive_file_link": str
  }
  ```

### 6. 前端 UI

- **位置**: `output_layer/frontend/src/pages/` 或作为现有页面的 Tab
- **新增页面**: Document Drafts (文档待确认)
- **功能**:
  - 列表展示所有待确认的文档草稿
  - 每条记录显示: 发件人、邮件主题、生成时间
  - 点击展开预览完整文档内容（Markdown 渲染）
  - 确认按钮 → 调用 confirm API → 显示 Drive 链接
  - 拒绝按钮 → 调用 reject API → 从列表移除

## 依赖复用

- `input_layer/connectors/gmail.py` - GmailConnector
- `input_layer/connectors/google_drive.py` - GoogleDriveConnector
- `reasoning_layer/llm/adapter.py` - LLMAdapter (Qwen)
- `common/config.py` - 配置管理

## 数据流

1. Worker 触发（定时或手动）
2. GmailConnector.fetch_records() 获取未读邮件
3. 对每封邮件进行分类，筛选 `important_customer_requirement`
4. 对匹配的邮件，使用 GoogleDriveConnector 搜索相关产品文档
5. 调用 Qwen LLM 生成文档内容
6. 将草稿存入 Worker 内存中的待确认列表
7. 前端通过 API 获取待确认列表并展示
8. 用户确认 → 调用 Drive API 创建文档 → 返回链接

## 错误处理

- Gmail 无法连接: 记录日志，跳过本次轮询
- Drive 无法连接: 跳过匹配步骤，使用邮件内容单独生成
- LLM 生成失败: 降级为简单的模板填充
- Drive 文档创建失败: 返回错误，前端提示用户重试

## 测试策略

- 单元测试: Worker 分类逻辑、文档生成逻辑
- 集成测试: Gmail/Drive API mock 测试
- 端到端测试: 完整流程手动验证
