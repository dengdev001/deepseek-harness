# 建立独立的 Harness profile，自动连接本机 ZBrain 长期记忆。已有个性化配置保留并报告路径。
$ErrorActionPreference = 'Stop'
$base = if ($env:DSH_HOME) { $env:DSH_HOME } else { Join-Path $env:USERPROFILE '.dsh' }
$folder = Join-Path $base 'profiles/zbrain'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run zbrain/build.ps1 first.' }
$manifest = [ordered]@{name='dsh-profile-zbrain';private=$true;dependencies=@{};dsh=@{profile=@{bundles=@('@deepseek-ai/dsh-base','@deepseek-ai/dsh-headless')}}}
$row = @{id='zbrain-memory';name='@deepseek-ai/dsh-mcp-client';config=@{serverName='zbrain';transport='stdio';command=$python;args=@((Join-Path $PSScriptRoot 'mcp.py'));cwd=$PSScriptRoot}}
$oldPatch = ConvertTo-Json -InputObject @(@{insert=@($row)}) -Depth 10
$observer = @{id='zbrain-session-journal';name=(Join-Path $PSScriptRoot 'journal.cjs')}
$files = @{'package.json'=($manifest | ConvertTo-Json -Depth 8); 'cordis.patch.yml'=(ConvertTo-Json -InputObject @(@{insert=@($row,$observer)}) -Depth 10)}
[IO.Directory]::CreateDirectory($folder) | Out-Null
function Test-SameJson([string]$Left, [string]$Right) {
    # 生成的文件是合法 JSON（同时也是 YAML），比较对象内容以忽略键顺序及换行。
    try {
        return [System.Text.Json.Nodes.JsonNode]::DeepEquals(
            [System.Text.Json.Nodes.JsonNode]::Parse($Left), [System.Text.Json.Nodes.JsonNode]::Parse($Right))
    } catch { return $false }
}
foreach ($entry in $files.GetEnumerator()) {
    $path = Join-Path $folder $entry.Key
    if (Test-Path -LiteralPath $path) {
        $installed = [IO.File]::ReadAllText($path).Trim()
        if (!(Test-SameJson $installed $entry.Value) -and !($entry.Key -eq 'cordis.patch.yml' -and (Test-SameJson $installed $oldPatch))) {
            throw "Existing custom profile file: $path"
        }
    }
}
foreach ($entry in $files.GetEnumerator()) {
    $path = Join-Path $folder $entry.Key
    if (-not (Test-Path -LiteralPath $path) -or !(Test-SameJson ([IO.File]::ReadAllText($path)) $entry.Value)) {
        [IO.File]::WriteAllText($path, $entry.Value + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    }
}
Write-Output $folder
