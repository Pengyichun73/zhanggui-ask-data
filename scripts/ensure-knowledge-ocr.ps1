[CmdletBinding()]
param(
    [ValidateSet('auto', 'gpu', 'cpu')][string]$Device = 'auto',
    [switch]$Build
)

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$cpuImage = 'zhanggui-ocr:local'
$gpuImage = 'zhanggui-ocr:gpu'
$baseArgs = @('compose', '--env-file', '.env', '-f', 'docker-compose.local.yml')

function Start-OcrContainer([string]$SelectedDevice, [bool]$Rebuild = $false) {
    $composeArgs = $baseArgs
    $image = $gpuImage
    if ($SelectedDevice -eq 'cpu') {
        $composeArgs += @('-f', 'docker-compose.ocr-cpu.yml')
        $image = $cpuImage
    }
    $composeArgs += @('--profile', 'ocr')
    $imageId = & docker image ls --quiet $image
    if ($LASTEXITCODE -ne 0) { throw '无法读取本机 OCR 镜像。' }
    if ($Rebuild -or !$imageId) {
        & docker @composeArgs build ocr | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "$SelectedDevice OCR 镜像构建失败。" }
    }
    & docker @composeArgs up -d --no-build --no-deps ocr | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$SelectedDevice OCR 容器启动失败。" }
    $deadline = [DateTime]::UtcNow.AddSeconds(180)
    while ([DateTime]::UtcNow -lt $deadline) {
        $details = & docker @composeArgs ps --all --format json ocr
        if ($LASTEXITCODE -ne 0) { throw '无法读取 OCR 容器状态。' }
        if ($details) {
            $container = @($details | ConvertFrom-Json)[0]
            if ($container.Health -eq 'healthy') { return }
            if ($container.State -in @('exited', 'dead') -or $container.Health -eq 'unhealthy') {
                throw "$SelectedDevice OCR 未正常就绪，请查看容器日志。"
            }
        }
        Start-Sleep -Seconds 2
    }
    throw "$SelectedDevice OCR 等待就绪超时。"
}

Push-Location $projectRoot
try {
    $cpuImageId = & docker image ls --quiet $cpuImage
    if ($LASTEXITCODE -ne 0) { throw '无法读取 OCR 基础镜像。' }
    if (!$cpuImageId) {
        & docker @baseArgs -f docker-compose.ocr-cpu.yml --profile ocr build ocr | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'OCR 基础镜像不可用，已停止启动。' }
    }
    $selected = $Device
    if ($Device -eq 'auto') {
        $gpuAvailable = $false
        try {
            & docker run --rm --network none --gpus all --entrypoint nvidia-smi $cpuImage -L 2>$null | Out-Null
            $gpuAvailable = $LASTEXITCODE -eq 0
        } catch {}
        $selected = if ($gpuAvailable) { 'gpu' } else { 'cpu' }
        if (!$gpuAvailable) { Write-Warning 'Docker GPU 不可用，当前启动回退到 CPU OCR。' }
    }
    try {
        Start-OcrContainer -SelectedDevice $selected -Rebuild:$Build
    } catch {
        if ($Device -ne 'auto' -or $selected -ne 'gpu') { throw }
        $diagnostics = Join-Path $projectRoot '.deploy/knowledge-ocr'
        [void][IO.Directory]::CreateDirectory($diagnostics)
        $failurePath = Join-Path $diagnostics ('gpu-start-' + [DateTime]::UtcNow.ToString('yyyyMMddHHmmss') + '.log')
        $_.Exception.Message | Out-File -LiteralPath $failurePath -Encoding utf8
        $containerId = & docker @baseArgs --profile ocr ps --all --quiet ocr
        if ($containerId) {
            $runningImage = & docker inspect --format '{{.Config.Image}}' $containerId
            if ($runningImage -eq $gpuImage) {
                & docker logs --tail 80 $containerId 2>&1 | Out-File -LiteralPath $failurePath -Append -Encoding utf8
            }
        }
        Write-Warning 'GPU OCR 未就绪，诊断已保留；本次切换到 CPU，入库继续等待健康检查。'
        $selected = 'cpu'
        Start-OcrContainer $selected
    }
    Write-Host "OCR 已就绪：$selected"
    Write-Output $selected
} finally {
    Pop-Location
}
