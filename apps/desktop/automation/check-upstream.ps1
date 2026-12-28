# 在临时 Git 索引中模拟合并已跟踪的工作区文件、ZBrain 与 alltools。
# 本命令不会移动分支，也不会改动日常使用的暂存区或工作区。
param([switch]$SkipFetch)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
function Invoke-Git([string[]]$Arguments) {
    $output = & git -C $root @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Git failed: $($Arguments[0])" }
    $output
}
# 用户从自己的公开仓库重新克隆时只有 origin，首次检查自动补齐官方远端。
if ('upstream' -notin @(Invoke-Git @('remote'))) {
    Invoke-Git @('remote','add','upstream','https://github.com/deepseek-ai/deepseek-harness.git')
}
if (-not $SkipFetch) { Invoke-Git @('fetch','--quiet','upstream','refs/heads/master:refs/remotes/upstream/master') }
$indexPath = Join-Path ([IO.Path]::GetTempPath()) ("zbrain-index-" + [guid]::NewGuid().ToString('N'))
$previous = $env:GIT_INDEX_FILE
try {
    $env:GIT_INDEX_FILE = $indexPath
    Invoke-Git @('read-tree','HEAD')
    Invoke-Git @('add','-u','--','.')
    Invoke-Git @('add','--','apps/desktop/automation','apps/desktop/src/automation.ts')
    # 预览必须包含新建且尚未提交的内置记忆设置页，避免遗漏同路径新增冲突。
    Invoke-Git @('add','--','packages/client/ui-plugin-manager/src/client/LongTermMemory.tsx',
        'packages/client/ui-plugin-manager/src/client/LongTermMemory.module.css',
        'packages/client/ui-plugin-manager/src/client/memory-locales.ts')
    if (Test-Path -LiteralPath (Join-Path $root 'alltools')) { Invoke-Git @('add','--','alltools') }
    $tree = Invoke-Git @('write-tree')
    $preview = Invoke-Git @('commit-tree',$tree,'-p','HEAD','-m','Temporary ZBrain upstream merge preview')
    & git -C $root merge-tree --write-tree --name-only $preview upstream/master
    $result = $LASTEXITCODE
    if ($result -gt 1) { throw "git merge-tree failed ($result)" }
} finally {
    $env:GIT_INDEX_FILE = $previous
    if (Test-Path -LiteralPath $indexPath) { Remove-Item -LiteralPath $indexPath }
}
exit $result
