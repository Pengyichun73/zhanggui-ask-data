param(
    [switch]$Build,
    [switch]$SkipMcp
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

Write-Host '[1/4] 检查 Docker 服务状态...' -ForegroundColor Cyan
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw 'Docker Desktop 未运行，请先启动 Docker Desktop 后重试。'
}

Write-Host '[2/4] 启动本机核心容器（tunnel / api / worker / frontend）...' -ForegroundColor Cyan
$composeArgs = @(
    'compose', '-p', 'zhanggui-offline',
    '-f', 'docker-compose.local.yml',
    '-f', 'docker-compose.public.yml',
    'up', '-d'
)
if ($Build) {
    $composeArgs += '--build'
}
$composeArgs += @('tunnel', 'api', 'worker', 'frontend')
& docker @composeArgs
if ($LASTEXITCODE -ne 0) {
    throw '本机核心容器启动失败，请检查 docker compose 输出。'
}

if (-not $SkipMcp) {
    Write-Host '[3/4] 启动本机 MCP 服务（端口 8011）...' -ForegroundColor Cyan
    & (Join-Path $PSScriptRoot 'Start-Mcp.ps1')
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'MCP 服务启动返回非零状态，请按需检查 Start-Mcp.ps1 输出。'
    }
} else {
    Write-Host '[3/4] 已跳过本机 MCP 服务启动（-SkipMcp）。' -ForegroundColor Yellow
}

Write-Host '[4/4] 核对本机服务健康状态...' -ForegroundColor Cyan
$healthy = $false
for ($i = 0; $i -lt 20; $i++) {
    try {
        $resp = Invoke-RestMethod -Uri 'http://127.0.0.1:18080/healthz' -TimeoutSec 3
        if ($resp.status -eq 'ready') {
            $healthy = $true
            Write-Host ("后端 API 就绪: status={0}, cache_backend={1}" -f $resp.status, $resp.cache_backend) -ForegroundColor Green
            break
        }
    } catch {
        Start-Sleep -Seconds 2
    }
}
if (-not $healthy) {
    Write-Warning '未在预期时间内读到 http://127.0.0.1:18080/healthz 就绪响应，请执行 docker logs zhanggui-offline-api-1 排查。'
}

Write-Host ''
Write-Host '当前本机运行容器：' -ForegroundColor Cyan
docker ps --filter 'name=zhanggui-offline-' --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'

Write-Host ''
Write-Host '本机访问地址：' -ForegroundColor Green
Write-Host '  - 本地前端页面 : http://127.0.0.1:15190'
Write-Host '  - 本地后端 API : http://127.0.0.1:18080/healthz'
if (-not $SkipMcp) {
    Write-Host '  - 本地 MCP 入口: http://127.0.0.1:8011/mcp'
}
Write-Host '  - 公网反向隧道 : zhanggui-offline-tunnel-1（将本机 3425 映射至服务器 127.0.0.1:13425）'
