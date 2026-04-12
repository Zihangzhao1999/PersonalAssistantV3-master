# 项目部署清单：新电脑 / 新用户

## Context

部署到新电脑或新用户时，需要配置所有外部服务的凭据、API密钥和OAuth令牌。本项目是一个多层AI代理系统，集成了Gmail、Asana、Jira、HubSpot、Google Drive等多种数据源。

---

## 一、必须配置的秘密文件

### 1. secrets/agent-analysis.env（核心配置）
从 `secrets/agent-analysis.env.example` 复制并填写以下内容：

```bash
cp secrets/agent-analysis.env.example secrets/agent-analysis.env
```

| 变量 | 说明 |
|------|------|
| `GMAIL_CLIENT_SECRET_FILE` | Google OAuth 客户端凭据文件路径 |
| `GMAIL_TOKEN_FILE` | Google OAuth 访问令牌文件路径 |
| `GOOGLE_DRIVE_FOLDER_NAME` | Google Drive 文件夹名称（通过名称查找，支持共享drive）|
| `ASANA_ACCESS_TOKEN` | Asana 个人访问令牌 |
| `ASANA_PROJECT_GID` | Asana 项目GID（当前为空）|
| `DASHSCOPE_API_KEY` | 阿里云 DashScope API Key（用于通义千问）|
| `RSS_FEED_URLS` | RSS 订阅源 URL |

### 2. Google OAuth 凭据
- `secrets/gmail/credentials.json` — 从 Google Cloud Console 下载
- `secrets/gmail/token.json` — 首次 OAuth 流程后自动生成

### 3. 其他可能的API凭据
- **Jira**: `JIRA_API_TOKEN`, `JIRA_SERVER_URL`, `JIRA_EMAIL`
- **HubSpot**: `HUBSPOT_API_KEY`
- **Postgres**: `POSTGRES_URL`（如果使用远程数据库）

---

## 二、服务配置

| 服务 | 默认地址 | 说明 |
|------|---------|------|
| Redis | `redis://127.0.0.1:6380/15` | 消息队列，需确保运行 |
| Memory API | `http://127.0.0.1:8000` | Memory 层 API |
| Reasoning API | `http://127.0.0.1:8001` | Reasoning 层 API |
| Output API | `http://127.0.0.1:8002` | Output 层 API |
| Frontend | `http://localhost:3000` | React 前端 |

---

## 三、Python 环境配置

1. **创建虚拟环境**（Python 3.11+）
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # macOS/Linux
   ```

2. **安装依赖**
   ```bash
   pip install -r requirements.txt
   ```

3. **安装 Node.js 依赖**（前端）
   ```bash
   cd output_layer/frontend && npm install
   ```

---

## 四、ML 模型下载

首次运行时会自动下载，也可手动执行：
```bash
python perception_layer/scripts/download_models.py --ensure
```

模型缓存目录：
- `perception_layer/data/fasttext/lid.176.bin`
- `perception_layer/data/models/`（spaCy、Sentence Transformers 等）

---

## 五、启动脚本

```bash
# macOS/Linux
chmod +x ./scripts/start_full_stack.sh
./scripts/start_full_stack.sh

# Windows
powershell -File ./scripts/start_full_stack.ps1
```

---

## 六、安全相关（生产环境需修改）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `OUTPUT_JWT_SECRET` | `output-layer-dev-secret` | **必须更换为强随机字符串** |
| `OUTPUT_AUTH_REQUIRED` | `false` | 建议改为 `true` |

---

## 七、示例数据（如需替换）

`perception_layer/data/custom_entities.txt` 包含示例实体：
- Acme Corp
- PROJ-123
- Finance Planning
- Customer Renewal

根据实际业务替换。

---

## 验证步骤

1. 确认 `secrets/agent-analysis.env` 存在且配置完整
2. 确认 Redis 在端口 6380 运行
3. 运行 `./scripts/start_full_stack.sh`
4. 访问 `http://localhost:3000` 确认前端启动
5. 测试 Gmail/Asana 等集成是否正常工作
