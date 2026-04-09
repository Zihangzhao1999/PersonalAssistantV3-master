# `agent-analysis` 命令行运行手册

## 前置条件
- 当前目录为仓库根目录
- 已激活可用的 Python 环境，或仓库内存在 `.venv`
- `output_layer/frontend` 已完成 `npm install`
- Redis 已启动，默认地址为 `redis://127.0.0.1:6380/15`
- 凭据已放到仓库内：
  - `secrets/agent-analysis.env`
  - `secrets/gmail/credentials.json`
  - `secrets/gmail/token.json`

## 最快验证全链路
```powershell
python .\run_mvp.py
```

成功标志：
- 终端打印 `MVP pipeline executed`
- 会看到 Input、Perception、Memory、Reasoning、Output 的处理统计

## 正式多服务模式

### 1. 启动 3 个 API
```powershell
.\scripts\start_formal_stack.ps1
```

### 2. 启动 Memory Writer
```powershell
python -m memory_layer.main_writer
```

### 3. 启动 Reasoning Event
```powershell
python -m reasoning_layer.main_event
```

### 4. 启动前端
```powershell
.\scripts\start_frontend_dev.ps1
```

### 5. 触发 Input
```powershell
python -m input_layer.main
```

### 6. 触发 Perception
```powershell
python -m perception_layer.main
```

## 验证地址
1. http://127.0.0.1:8000/health
2. http://127.0.0.1:8001/health
3. http://127.0.0.1:8002/health
4. http://127.0.0.1:3000

## 停止方式
- 停止 API：
```powershell
.\scripts\stop_formal_stack.ps1
```
- 停止整套项目：
```powershell
.\scripts\stop_full_stack.ps1
```
- `Memory Writer`、`Reasoning Event`、前端 dev server 也可以直接在各自终端按 `Ctrl+C`

## 说明
- `input_layer.main` 和 `perception_layer.main` 仍是单次触发，不是常驻服务。
- 正式 secrets 主路径已经改成仓库内 `secrets/`，外部 PowerShell loader 仅作为兼容 fallback。
## Input Source Notes
- Gmail and Google Drive use the shared OAuth files in `secrets/gmail/credentials.json` and `secrets/gmail/token.json`.
- Asana uses `ASANA_ACCESS_TOKEN` and `ASANA_PROJECT_GID` from `secrets/agent-analysis.env`.
- RSS now uses `RSS_FEED_URLS` from `secrets/agent-analysis.env`. Configure one or more feed URLs as a comma-separated list.
- If Gmail or Asana disappear because of old incremental cursors, run:

```powershell
python -m input_layer.scripts.reset_sync_state
```

- The reset command only clears `gmail` and `asana` sync state once. After the next successful sync, the system goes back to normal incremental behavior.
