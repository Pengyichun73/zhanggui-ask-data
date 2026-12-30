param(
    [switch]$Build,
    [switch]$SkipMcp,
    [string]$EcsIp = '',
    [switch]$SyncEcsIp
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Sync-EcsHostIp {
    param([string]$TargetIp)
    if (-not $TargetIp -or $TargetIp -notmatch '^\d{1,3}(\.\d{1,3}){3}$') {
        throw "无效的 ECS IPv4 地址: $TargetIp"
    }
    foreach ($envFile in @('.env', '.deploy/public-access/runtime.env')) {
        if (Test-Path $envFile) {
            $content = Get-Content $envFile -Raw
            if ($content -match '(?m)^SERVER_SSH_HOST=.*$') {
                $updated = [regex]::Replace($content, '(?m)^SERVER_SSH_HOST=.*$', "SERVER_SSH_HOST=$TargetIp")
                Set-Content -Path $envFile -Value $updated -NoNewline
                Write-Host "  已同步 SERVER_SSH_HOST=$TargetIp -> $envFile" -ForegroundColor Green
            }
        }
    }
    if ((Test-Path 'deploy/ssh/known_hosts') -and (Get-Command ssh-keyscan -ErrorAction SilentlyContinue)) {
        $existing = Get-Content 'deploy/ssh/known_hosts' -Raw -ErrorAction SilentlyContinue
        $scan = ssh-keyscan -T 5 -H $TargetIp 2>$null
        if ($scan -and ($existing -notlike "*$TargetIp*")) {
            Add-Content -Path 'deploy/ssh/known_hosts' -Value $scan
            Write-Host "  已追加 SSH 主机指纹 -> deploy/ssh/known_hosts" -ForegroundColor Green
        }
    }
}

Write-Host '[0/4] 检查 ECS 公网 IP 同步选项...' -ForegroundColor Cyan
if ($EcsIp) {
    Sync-EcsHostIp -TargetIp $EcsIp
} elseif ($SyncEcsIp) {
    $aliyun = Get-Command aliyun -ErrorAction SilentlyContinue
    if ($aliyun) {
        $region = if ($env:ECS_REGION_ID) { $env:ECS_REGION_ID } else { 'cn-heyuan' }
        $rawJson = & aliyun ecs DescribeInstances --RegionId $region --PageSize 20 2>$null
        if ($LASTEXITCODE -eq 0 -and $rawJson) {
            $parsed = $rawJson | ConvertFrom-Json
            $running = $parsed.Instances.Instance | Where-Object { $_.Status -eq 'Running' } | Select-Object -First 1
            $detected = if ($running.EipAddress.IpAddress) { $running.EipAddress.IpAddress } else { $running.PublicIpAddress.IpAddress | Select-Object -First 1 }
            if ($detected) {
                Sync-EcsHostIp -TargetIp $detected
            } else {
                Write-Warning "未从阿里云 CLI 探测到运行中的 ECS 公网 IP，将继续使用当前 .env 配置。"
            }
        }
    } else {
        Write-Host '  本机未安装 aliyun CLI，尝试通过 scripts/public-access/operations.mjs resolve 同步 ECS IP...' -ForegroundColor Yellow
        if ((Get-Command node -ErrorAction SilentlyContinue) -and (Test-Path 'scripts/public-access/operations.mjs')) {
            & node scripts/public-access/operations.mjs resolve --start-if-stopped
        } else {
            Write-Warning '如需手动同步请传入 -EcsIp <公网IP>。'
        }
    }
    Write-Host '  [提醒] 本机隧道接管公网流量时，请保持 ECS 上 zg-cloudflared 处于停止状态，避免双活分流。' -ForegroundColor DarkYellow
}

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
    $mcpArgs = @{}
    if ($Build) { $mcpArgs['Build'] = $true }
    & (Join-Path $PSScriptRoot 'Start-Mcp.ps1') @mcpArgs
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
