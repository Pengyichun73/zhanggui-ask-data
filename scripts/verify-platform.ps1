param(
    [switch]$Start, [switch]$Smoke, [switch]$Load, [switch]$AfterSmoke,
    [ValidateSet('analytics', 'knowledge', 'service', 'logistics', 'postsale', 'write_blocked')]
    [string[]]$Cases
)

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonPath = Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $pythonPath)) { throw '需要已有 backend/.venv Python 环境；本脚本不自动安装依赖。' }
$previousEncoding = $env:PYTHONIOENCODING
Push-Location $projectRoot
try {
    $env:PYTHONIOENCODING = 'utf-8'
    $arguments = @((Join-Path $PSScriptRoot 'verify-platform.py'))
    if ($Start) { $arguments += '--start' }
    if ($Smoke) { $arguments += '--smoke' }
    if ($Load) { $arguments += '--load' }
    if ($AfterSmoke) { $arguments += '--after-smoke' }
    if ($Cases) { $arguments += @('--cases') + $Cases }
    & $pythonPath @arguments
    if ($LASTEXITCODE -ne 0) { throw '验收包含失败或阻断项，请查看本轮 report.json。' }
} finally {
    if ($null -eq $previousEncoding) { Remove-Item Env:PYTHONIOENCODING -ErrorAction SilentlyContinue }
    else { $env:PYTHONIOENCODING = $previousEncoding }
    Pop-Location
}
