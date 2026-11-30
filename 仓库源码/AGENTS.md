完整验收：`python -m app.check`。快速检查：`python -m app.check --quick`。

# 项目地图

- app/ 装配桌面窗口、验收入口及可续跑流程。
- agent_core.py 管理模型和四个内置工具的调用循环。
- agent_tools.py、shell_runner.py 负责工作区访问和终端进程。
- skills/ 保存各技能的目录头、流程和脚本。
- customization.py 负责规则注入、工具 Hook 和只读审查。
- app/readiness.py、app/parallel.py、app/review_engine.py 对应课程增量 D、E、F。
- app/cli.py 提供 readiness、parallel、review、review-eval 子命令。
- tests/ 固定安全边界与回归测试，tests/fixtures/ 是带标签的教学评审考卷。

# 构建与测试

- 基线自检：python -m app.selftest。
- 技能报告：python -m app.inspect skills --out skill_report.json。
- Windows 安装包：powershell -ExecutionPolicy Bypass -File build.ps1。
- v1.5 三份报告：python -m app readiness；python -m app parallel；python -m app review-eval。
- 首次设置提交钩子：powershell -ExecutionPolicy Bypass -File setup-hooks.ps1。

# 代码风格

- 界面线程只处理显示，通过事件队列接收工具结果。
- 写入保持原子替换；新增工具参数必须在执行前校验。
- 验收报告必须由程序打印，保存实测结果。

# 坑

- 文件工具必须经过 workspace_path；工作区以用户所选目录为准。
- 普通终端命令与测试执行需要在界面授权。
- MCP 进程 stdout 只放 JSON-RPC 消息。
- 真实密钥在环境变量或应用设置中提供，不放入项目文件。
- 并行工位只在当前源码的临时 Git 快照中运行；默认离线脚本驱动 Agent，--live 才调用现有模型。
- review 是静态规则评审，只看新增行。未支持文件、解析失败不得宣布通过。
- 评审规则与四专科说明在 skills/review-code/；漏报必须保留在考卷中。
