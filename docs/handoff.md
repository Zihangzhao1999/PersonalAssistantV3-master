# Handoff

## 当前状态
- 项目主链路可运行。
- 推荐优先用 `python .\run_mvp.py` 做冒烟验证。
- 正式多服务模式依赖仓库内 `secrets/`，不再要求先 source 外部 loader。

## 运行入口
- `run_mvp.py`
- `scripts/start_formal_stack.ps1`
- `scripts/start_frontend_dev.ps1`
- `.vscode/tasks.json`

## 凭据约定
- `secrets/agent-analysis.env`
- `secrets/gmail/credentials.json`
- `secrets/gmail/token.json`
- Gmail / Drive 共用 OAuth
- Asana / Qwen 走 env 变量

## 注意事项
- `input_layer.main`、`perception_layer.main` 仍是 one-shot。
- Qwen 是否可用取决于当前 key 对指定模型的权限。
- 旧 Windows 外部 loader 仍保留兼容，但不再是默认路径。

## 建议优先查看
- `common/runtime_env.py`
- `common/local_runtime.py`
- `scripts/start_formal_stack.ps1`
- `.vscode/tasks.json`
