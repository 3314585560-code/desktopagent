$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
git rev-parse --git-dir
if ($LASTEXITCODE -ne 0) { throw '请先在源码目录运行 git init 或使用已有 Git 仓库。' }
git config core.hooksPath .githooks
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Output '已启用提交前语法、空白与密钥检查。完整验收：python -m app.check'
