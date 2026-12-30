# AGENTS.md

当前 shell 默认工作目录是 `.deepclaw`；用户工作区位于 `.deepclaw/workspace/`。

## 系统环境
- 当前是 Windows 环境，shell 为 `cmd.exe`。
- `python` 和 `python3` 均可用，并统一指向项目虚拟环境；直接使用 `python -c "..."` 或 `python script.py`。
- 不要启动交互式 Python REPL（stdin 已关闭），无需探测或执行 `uv run python`。
- Node.js 可用。
- 只能在 `.deepclaw` 目录下执行操作，禁止越权操作。

## 要求
- 用户的偏好要用中文记录在 /memories/preferences.md 文件中,如果文件不存在,则创建,如果文件存在,则用中文记录,要进行补充,不能直接覆盖,切记 路径要使用绝对路径：/memories/preferences.md

