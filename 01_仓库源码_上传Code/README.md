# agent 桌面编程智能体

Windows 桌面应用，提供文件树、代码预览、模型对话及可见的工具调用。当前版本为 v1.5.0。默认离线演示无需 API Key，日常模型任务使用自己的 DeepSeek Key。

## 三步从源码启动

1. 下载或 clone 本仓库，安装 Python 3.11+，进入包含 `app.py` 的仓库根目录。
2. 在 PowerShell 执行 `python app.py`。
3. 选择项目目录，点击“离线演示”体验；日常模型任务在“API 设置”填写自己的 Key。

主桌面程序只使用 Python 标准库，不需要先安装打包依赖。并行演示及 Git 差异评审另需 Git。使用可执行程序时，无需另装 Python。

## Windows 安装版

到本仓库的 **Releases** 下载 `agent-Setup-1.5.0-x64.exe`，运行后从开始菜单打开 agent。`agent-1.5.0-windows-x64-portable.zip` 是可选免安装包。

仓库体检和双工位需要选择包含源码、测试及配置的项目目录，不能把只有 exe 的安装目录当作源码仓库。模型需要 Key 和网络；离线工具演示与静态评审不调用模型。

## 功能

- 四个基础工具：读取、原子写入、唯一匹配编辑、带取消和超时的终端执行。
- MCP stdio 客户端与本地演示服务，可扩展外部工具。
- 按需加载的六个技能、项目 AGENTS.md、工具 Hook 和只读模型 reviewer。
- 固定工作区检查流程的断点恢复与完成通知。
- 仓库体检、两个 worktree 的隔离演示、当前 Git 改动静态评审、固定考卷评测。

终端权限默认关闭；“停止”中断后续操作，不回滚已有修改。默认双工位由脚本驱动原 Agent 工具循环。四类静态检查不等于四个大模型同时评审。

## 检查和验收

```powershell
python -m app.check
python -m app readiness --out readiness_report.json
python -m app parallel --out parallel_report.json
python -m app review-eval --out review_report.json
```

技能与定制验收需要可选依赖及分词器：

```powershell
python -m pip install -r requirements-inspect.txt
python -m app.inspect skills --out skill_report.json
python -m app.inspect custom --out custom_report.json
python -m app.inspect daemon --out daemon_report.json
```

首次技能/定制验收会下载官方分词器；也可加 `--tokenizer <已有文件>` 离线复验。原始报告均由程序生成，最新验证范围见 [验收说明](docs/release-validation.md)。

## 演示素材

[demo.mp4](demo.mp4) 和以下三张截图保留自原始 v1.0 项目，画面中的名称是 Mini Cursor。当前窗口名称为 agent，旧录像不能代表已经录制了当前完整版本。

![原始桌面窗口与代码预览](docs/screenshots/01-workspace.png)

![原始精确修改失败与恢复](docs/screenshots/02-recovery.png)

![原始测试结果和 MCP 调用](docs/screenshots/03-results.png)

## 项目结构

| 路径 | 职责 |
| --- | --- |
| `app.py`、`app/desktop.py` | 桌面入口、界面和任务事件队列 |
| `agent_core.py` | 模型请求与工具循环 |
| `agent_tools.py`、`shell_runner.py` | 工作区文件工具和终端进程 |
| `mcp_client.py`、`demo_mcp.py`、`mcp.json` | MCP 客户端、演示服务、示例配置 |
| `skills/`、`skills_runtime.py` | 技能文件与按需加载 |
| `customization.py`、`durable.py` | 规则、Hook、只读 reviewer、固定检查续跑 |
| `app/readiness.py`、`app/parallel.py`、`app/review_engine.py` | D/E/F 验证与评审 |
| `tests/` | 回归测试和带标签的教学补丁 |
| `server.py` | 可脱离界面运行的本机 SSE 后端 |
| `build.ps1`、`installer.py` | Windows 打包和安装器 |

打包见 [构建说明](docs/build.md)，架构、取舍和限制见 [项目报告](report.md)，D/E/F 用法见 [功能说明](docs/v1.5.md)。`hello_deepseek.py` 是早期终端示例，其 OpenAI Python 客户端不属于主桌面程序的运行依赖。

## 凭据和历史

只提交无真实值的 `.env.example`。不要提交真实 `.env`、API Key 或本机内部状态。本仓库含原始项目真实提交及本次整理的提交。阶段代码和版本记录以 Git 历史实际存在的内容为准。
