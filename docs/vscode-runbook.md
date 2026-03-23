# VS Code 运行手册

## 工作区约定
- 打开仓库根目录
- 解释器优先使用当前激活环境，或仓库内 `.venv`
- 凭据文件放在仓库内：
  - `secrets/agent-analysis.env`
  - `secrets/gmail/credentials.json`
  - `secrets/gmail/token.json`

## 推荐启动顺序

### 快速验证
在 `Run and Debug` 中运行：
- `Run MVP Pipeline`

### 正式多服务模式
在 `Terminal -> Run Task` 中运行：
1. `Stack: Start Full VS Code Stack`
2. `Input: Trigger Once`
3. `Perception: Trigger Once`

## 健康检查
- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8001/health`
- `http://127.0.0.1:8002/health`
- `http://127.0.0.1:3000`

## 停止方式
- API：`Stack: Stop Formal APIs`
- 全栈：运行 `.\scripts\stop_full_stack.ps1`
- Writer / Event / Frontend：在 VS Code 中使用 `Terminate Task`

## 说明
- 当前 VS Code 任务已经不再绑定机器专属的 Python、Node 或外部用户目录路径。
- 正式 secrets 主路径已经改成仓库内 `secrets/`。
