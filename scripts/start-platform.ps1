param(
    [switch]$Build,
    [ValidateSet('Local', 'Legacy')][string]$Mode = 'Local',
    [switch]$Ingest
)

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonPath = Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $pythonPath)) { $pythonPath = 'python' }
$previousPythonEncoding = $env:PYTHONIOENCODING
Push-Location $projectRoot
try {
    $env:PYTHONIOENCODING = 'utf-8'
    if ($Mode -eq 'Legacy') {
        if ($Ingest) { throw 'Legacy 模式不接受 -Ingest，请使用本机分离配置。' }
        & $pythonPath (Join-Path $PSScriptRoot 'prepare-docker-env.py')
        if ($LASTEXITCODE -ne 0) { throw '容器配置准备失败。' }
        $baseArgs = @('compose', '--env-file', '.env.docker')
    } else {
        if (!(Test-Path -LiteralPath (Join-Path $projectRoot '.env'))) { throw '请先按照 deploy/local.env.example 配置本机根 .env。' }
        $baseArgs = @('compose', '--env-file', '.env', '-f', 'docker-compose.local.yml')
        if ($Ingest) { $baseArgs += @('--profile', 'ingest') }
        Write-Output '本机模式：启动前端、API、业务 Worker 与 SSH 数据隧道；不建立公网 API 反向转发。显式 -Ingest 才选择入库容器。'
    }
    $composeArgs = $baseArgs + @('up', '-d')
    if ($Build) { $composeArgs += '--build' }
    if ($Mode -eq 'Local') {
        $composeArgs += @('tunnel', 'api', 'worker', 'frontend')
        if ($Ingest) { $composeArgs += 'knowledge-ingest' }
    }
    & docker @composeArgs
    if ($LASTEXITCODE -ne 0) { throw '统一平台启动失败，请查看 docker compose 日志。' }
    & docker @baseArgs ps
    if ($Mode -eq 'Local') {
        $frontendPort = & docker @baseArgs port frontend 80
        if ($LASTEXITCODE -ne 0) { throw '无法读取本机前端端口，请查看 frontend 容器状态。' }
        Write-Output "本机入口：http://${frontendPort}（同源 /api 由 Nginx 转发，不需要公网域名或 Vercel）"
    }
} finally {
    if ($null -eq $previousPythonEncoding) { Remove-Item Env:PYTHONIOENCODING -ErrorAction SilentlyContinue }
    else { $env:PYTHONIOENCODING = $previousPythonEncoding }
    Pop-Location
}
