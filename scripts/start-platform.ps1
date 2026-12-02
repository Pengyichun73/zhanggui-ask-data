param([switch]$Build)

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonPath = Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $pythonPath)) { $pythonPath = 'python' }
$previousPythonEncoding = $env:PYTHONIOENCODING
Push-Location $projectRoot
try {
    $env:PYTHONIOENCODING = 'utf-8'
    & $pythonPath (Join-Path $PSScriptRoot 'prepare-docker-env.py')
    if ($LASTEXITCODE -ne 0) { throw '容器配置准备失败。' }
    $composeArgs = @('compose', '--env-file', '.env.docker', 'up', '-d')
    if ($Build) { $composeArgs += '--build' }
    & docker @composeArgs
    if ($LASTEXITCODE -ne 0) { throw '统一平台启动失败，请查看 docker compose 日志。' }
    & docker compose --env-file .env.docker ps
} finally {
    if ($null -eq $previousPythonEncoding) { Remove-Item Env:PYTHONIOENCODING -ErrorAction SilentlyContinue }
    else { $env:PYTHONIOENCODING = $previousPythonEncoding }
    Pop-Location
}
