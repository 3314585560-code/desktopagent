# Windows x64 构建与安装包

在仓库根目录使用 Python 3.14 x64 构建。本次打包使用 Python 3.14.6、PyInstaller 6.22.3。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -Version 1.5.0
```

第一阶段输出 `build/bundle/agent.exe`，第二阶段输出 `release/agent-Setup-1.5.0-x64.exe`。安装器将主程序复制到当前用户目录并创建开始菜单入口。上传时把安装器放入 GitHub Release Assets，不提交到源码根目录。

源码只需 Python 标准库。打包依赖与技能验收依赖分别固定在 `requirements-build.txt` 和 `requirements-inspect.txt`。主界面资源、技能和固定考卷均通过 PyInstaller 一并打包。

可以只解出安装器 payload 做一致性检查，不创建系统快捷方式：

```powershell
.\release\agent-Setup-1.5.0-x64.exe --verify .\build\installer-verify
```

该检查不等同于用户点击安装后的完整人工验收。另需确认目标 Windows 机器可以打开窗口并进行实际任务演示。

## 独立后端

```powershell
python server.py --workspace .\build\sse-demo
```

在另一终端执行：

```powershell
'{"demo":true}' | curl.exe -N -H "Content-Type: application/json" --data-binary "@-" http://127.0.0.1:8765/run
```

后端是标准库实现的 SSE 服务。首次演示使用新的专用目录，日常模型模式通过环境变量提供 Key，只有显式给出 `--allow-shell` 才允许命令。

## MCP 配置

`mcp.json` 仅启用本地演示服务，不含真实凭据。额外 stdio 服务的配置由使用者在界面选择可信 JSON。相对路径以选中的工作区为准。
