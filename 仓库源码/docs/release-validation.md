# v1.5.0 验收范围和结果

2026-11-30 对本次整理的源码与 Windows 程序进行了验证。主程序构建使用 Python 3.14.6、PyInstaller 6.22.3。

| 项目 | 本次实际结果 | 证据 |
| --- | --- | --- |
| 四工具基线及回归 | 基线通过，20 项回归通过 | readiness_report.json 的 checks |
| 技能 | 6 个技能，disclosure_ratio=10.5127，误触发 0 | skill_report.json |
| 定制 | 5 次拒绝，主上下文增量 21 tokens | custom_report.json |
| 续跑 | 从第 4 步恢复，幂等检查通过 | daemon_report.json |
| 本地仓库体检 | L3，一条命令检查通过 | readiness_report.json |
| 双工位 | 两路通过，冲突文件 0 | parallel_report.json |
| 固定教学考卷 | 命中 11/12，召回 91.67%，误报 0 | review_report.json |
| 打包后入口 | readiness、parallel、review-eval 均通过 | 本次发布前运行记录 |
| 新版安装器 payload | 解出文件与验收用 agent.exe SHA256 一致 | Release SHA256SUMS 与发布包核对 |
| 历史安装器 | 原包 v1.0.0 安装器可向临时目录解出程序 | 仅检查 payload 解包 |

主程序 SHA256：`dbfcbd643d2ac14905cc75d754c9c4bb614f046163ffe5adaafd63abe3e494b2`。

所有 JSON 由程序执行生成。技能与定制决策使用受控模型替身；默认双工位使用预设工具流程；新增评审使用静态规则。没有使用真实 Key 重新测量线上模型能力。安装器做了 payload 一致性检查，没有在目标系统进行完整的点击安装与课堂现场验收。

本地 L3 是本课程的可执行判据，不是外部认证。固定考卷不是团队真实历史 PR。视频与截图沿用原始基线，需按课程要求确认是否重录当前版本。
