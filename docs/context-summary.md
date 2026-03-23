# Context Summary

## 项目当前状态
- 当前代码库可运行，`run_mvp.py` 和正式多服务模式都可用。
- 全量 `unittest`、`compileall`、前端 `tsc --noEmit` 应保持通过。
- 运行时 secrets 主路径已切到仓库内 `secrets/`，旧 Windows loader 仅作为 fallback。

## 本线程已完成的关键改动
- Input：统一认证中心、Gmail/Drive OAuth 共用、Asana 接入、repo-local secrets 主路径。
- Perception：正式模型链自动准备，入口已接统一运行时 env。
- Memory：版本/TTL/补偿、Redis consumer group、FastAPI、NetworkX current projection。
- Reasoning：事件 / 查询 / 定时入口、LLM 基线、反馈配置更新。
- Output：问答入口、自动分发、JWT/SQLite、回归修复。
- VS Code / Scripts：去掉机器专属绝对路径，统一改成 repo-relative 或动态发现。

## 当前推荐运行方式
### 最短验证
```powershell
python .\run_mvp.py
```

### 正式多服务模式
1. `.\scripts\start_formal_stack.ps1`
2. `python -m memory_layer.main_writer`
3. `python -m reasoning_layer.main_event`
4. `.\scripts\start_frontend_dev.ps1`
5. `python -m input_layer.main`
6. `python -m perception_layer.main`

## 当前仍需注意的事项
- `input_layer.main` 和 `perception_layer.main` 仍是单次触发，不是常驻服务。
- Chroma telemetry 已做抑制，但个别环境仍可能有非阻塞警告。
- Windows 上偶发的临时目录清理 `PermissionError` 不影响主流程成功。
- Qwen 能否正常调用仍取决于 `DASHSCOPE_API_KEY` 对当前模型是否有权限。

## 本地凭据与环境约定
- 正式 secrets 路径：
  - `secrets/agent-analysis.env`
  - `secrets/gmail/credentials.json`
  - `secrets/gmail/token.json`
- Gmail 和 Google Drive 继续共用 OAuth 文件。
- Asana 使用 `ASANA_ACCESS_TOKEN` 和 `ASANA_PROJECT_GID`。
- Qwen 使用 `DASHSCOPE_API_KEY`，可选 `DASHSCOPE_MODEL`。

## 后续接手建议
- 优先查看：
  - `scripts/start_formal_stack.ps1`
  - `.vscode/tasks.json`
  - `run_mvp.py`
  - `docs/cli-runbook.md`
- 后续如果继续推进跨平台部署，重点看 `common/runtime_env.py` 和 `common/local_runtime.py`。
