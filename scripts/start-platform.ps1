param(
    [switch]$Build,
    [ValidateSet('Local', 'Legacy')][string]$Mode = 'Local',
    [switch]$Ingest,
    [switch]$OcrGpu,
    [switch]$OcrCpu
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
        if ($OcrGpu -or $OcrCpu) { throw 'OCR 设备选项仅支持本机分离 Compose。' }
        if ($Ingest) { throw 'Legacy 模式不接受 -Ingest，请使用本机分离配置。' }
        & $pythonPath (Join-Path $PSScriptRoot 'prepare-docker-env.py')
        if ($LASTEXITCODE -ne 0) { throw '容器配置准备失败。' }
        $baseArgs = @('compose', '--env-file', '.env.docker')
    } else {
        if (!(Test-Path -LiteralPath (Join-Path $projectRoot '.env'))) { throw '请先按照 deploy/local.env.example 配置本机根 .env。' }
        $baseArgs = @('compose', '--env-file', '.env', '-f', 'docker-compose.local.yml')
        $runtimeEnv = Join-Path $projectRoot '.deploy/public-access/runtime.env'
        if (Test-Path -LiteralPath $runtimeEnv -PathType Leaf) {
            $baseArgs = @('compose', '--env-file', '.env', '--env-file', $runtimeEnv, '-f', 'docker-compose.local.yml')
        }
        if ($OcrGpu -and $OcrCpu) { throw '-OcrGpu 和 -OcrCpu 不能同时使用。' }
        if ($Ingest) {
            $ocrConfiguration = & $pythonPath -c "import json; from zhanggui.core.config import load_settings; settings=load_settings(); print(json.dumps({'device':settings.knowledge_ocr_device,'enabled':settings.knowledge_ocr_enabled}))"
            if ($LASTEXITCODE -ne 0) { throw '无法读取 OCR 配置。' }
            $ocrConfiguration = $ocrConfiguration | ConvertFrom-Json
            if ($ocrConfiguration.enabled) {
                $device = $ocrConfiguration.device
                if ($OcrGpu) { $device = 'gpu' }
                if ($OcrCpu) { $device = 'cpu' }
                try {
                    $resolvedDevice = & (Join-Path $PSScriptRoot 'ensure-knowledge-ocr.ps1') -Device $device -Build:$Build
                    if (!$?) { throw 'OCR 辅助服务未准备完成。' }
                    if ($resolvedDevice -eq 'cpu') { $baseArgs += @('-f', 'docker-compose.ocr-cpu.yml') }
                } catch {
                    Write-Warning 'OCR 辅助服务未就绪，入库将保留可用文本层；整份没有可用文字的文档仍会暂停批次。'
                }
            }
        }
        if ($Ingest) { $baseArgs += @('--profile', 'ingest') }
        Write-Output '本机模式：启动前端、API、业务 Worker 与 SSH 数据隧道；不建立公网 API 反向转发。显式 -Ingest 才选择入库容器。'
    }
    $composeArgs = $baseArgs + @('up', '-d')
    if ($Mode -eq 'Local') {
        $selectedServices = @('tunnel', 'api', 'worker', 'frontend')
        if ($Ingest) { $selectedServices += 'knowledge-ingest' }
        if ($Build) {
            & docker @baseArgs build @selectedServices
            if ($LASTEXITCODE -ne 0) { throw '本机应用镜像构建失败。' }
        }
        $composeArgs += '--no-build'
        $composeArgs += $selectedServices
    } elseif ($Build) {
        $composeArgs += '--build'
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
