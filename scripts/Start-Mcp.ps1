param([switch]$Build)
. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$previousGateway = $env:MCP_CONTAINER_GATEWAY
$previousHostPort = $env:MCP_HOST_PORT
$createdContainer = $null
$runtimePortPath = Join-Path $script:ZhangguiRuntime 'mcp-port.json'

function Select-McpHostPort {
    $configured = $env:MCP_HOST_PORT
    if ($configured -and $configured -notmatch '^(?:[1-9]\d{3,4})$') { throw 'MCP_HOST_PORT 必须是有效的本机端口。' }
    $candidates = if ($configured) { @([int]$configured) } else { @(8011) + (18011..18111) }
    foreach ($candidate in $candidates) {
        $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $candidate)
        try {
            $listener.Start()
            return $candidate
        } catch {
        } finally {
            $listener.Stop()
        }
    }
    throw '没有可用的 MCP 本机回环端口；请设置 MCP_HOST_PORT 后重试。'
}

$lock = [IO.File]::Open((Join-Path $script:ZhangguiRuntime 'lifecycle.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
try {
    $tunnels = @(& docker ps -q --filter 'label=com.docker.compose.project=zhanggui-offline' --filter 'label=com.docker.compose.service=tunnel')
    if ($LASTEXITCODE -ne 0 -or $tunnels.Count -ne 1) { throw '必须先启动本项目唯一 SSH 隧道。' }
    $tunnel = (& docker inspect $tunnels[0] | ConvertFrom-Json)[0]
    if ($LASTEXITCODE -ne 0 -or $tunnel.State.Health.Status -ne 'healthy') { throw 'SSH 隧道尚未就绪。' }
    $networks = @($tunnel.NetworkSettings.Networks.PSObject.Properties | Where-Object {
        $network = (& docker network inspect $_.Name | ConvertFrom-Json)[0]
        $LASTEXITCODE -eq 0 -and $network.Labels.'com.docker.compose.project' -eq 'zhanggui-offline' -and $network.Labels.'com.docker.compose.network' -eq 'offline'
    })
    if ($networks.Count -ne 1) { throw '无法唯一确认本项目网络。' }
    $gateway = $networks[0].Value.Gateway
    if ($gateway -notmatch '^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)') { throw '项目网络网关不是私有 IPv4。' }
    $env:MCP_CONTAINER_GATEWAY = $gateway
    $hostPort = Select-McpHostPort
    $env:MCP_HOST_PORT = [string]$hostPort
    @{ hostPort = $hostPort; containerPort = 8011; updatedAt = [DateTime]::UtcNow.ToString('O') } |
        ConvertTo-Json | Set-Content -LiteralPath $runtimePortPath -Encoding UTF8
    $compose = @(Get-ZhangguiCompose) + @('-f', (Join-Path $script:ZhangguiRoot 'docker-compose.mcp.yml'), '--profile', 'mcp')
    $sourceFiles = @(Get-ChildItem (Join-Path $script:ZhangguiRoot 'backend/src') -File -Recurse | Where-Object { $_.Extension -eq '.py' }) + @(Get-Item (Join-Path $script:ZhangguiRoot 'backend/pyproject.toml'), (Join-Path $script:ZhangguiRoot 'backend/Dockerfile.mcp'), (Join-Path $script:ZhangguiRoot 'docker-compose.mcp.yml'))
    $sourceText = ($sourceFiles | Sort-Object FullName | ForEach-Object { $_.FullName.Substring($script:ZhangguiRoot.Length) + ':' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }) -join "`n"
    $sourceHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($sourceText)))
    $stampPath = Join-Path $script:ZhangguiRoot '.deploy/mcp-sdk/runtime-build.json'
    if ($Build) {
        & docker @compose build mcp
        if ($LASTEXITCODE -ne 0) { throw 'MCP 镜像构建失败；现有服务未重启。' }
        $imageId = & docker image inspect --format '{{.Id}}' zhanggui-mcp:local
        if ($LASTEXITCODE -ne 0) { throw '无法读取构建镜像。' }
        New-Item -ItemType Directory -Force (Split-Path $stampPath) | Out-Null
        @{ sourceHash = $sourceHash; imageId = $imageId } | ConvertTo-Json | Set-Content -LiteralPath $stampPath -Encoding utf8
    }
    if (-not (Test-Path -LiteralPath $stampPath)) { throw '尚无构建记录，请使用 -Build。' }
    $stamp = Get-Content -LiteralPath $stampPath -Raw | ConvertFrom-Json
    $currentImage = & docker image inspect --format '{{.Id}}' zhanggui-mcp:local
    if ($LASTEXITCODE -ne 0 -or $stamp.sourceHash -ne $sourceHash -or $stamp.imageId -ne $currentImage) { throw 'MCP 源码或镜像已变化，请使用 -Build。' }
    $existingContainers = @(& docker ps -aq --filter 'label=com.docker.compose.project=zhanggui-offline' --filter 'label=com.docker.compose.service=mcp')
    if ($LASTEXITCODE -ne 0 -or $existingContainers.Count -gt 1) { throw '无法唯一核对已有 MCP 容器。' }
    & docker @compose up -d --no-deps mcp
    if ($LASTEXITCODE -ne 0) { throw 'MCP 启动失败。' }
    $currentContainer = & docker ps -q --filter 'label=com.docker.compose.project=zhanggui-offline' --filter 'label=com.docker.compose.service=mcp'
    if ($LASTEXITCODE -ne 0 -or -not $currentContainer) { throw '无法确认 MCP 容器身份。' }
    if ($currentContainer -notin $existingContainers) { $createdContainer = $currentContainer }
    $ready = $false
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        $status = & curl.exe --silent --output NUL --write-out '%{http_code}' --max-time 2 --noproxy '*' -X POST "http://127.0.0.1:$hostPort/mcp"
        if ($LASTEXITCODE -eq 0 -and $status -eq '401') { $ready = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'MCP 未返回预期认证拒绝；请检查本项目 MCP 状态，不会回退旧入口。' }
    Write-Output "MCP 本机入口已就绪：http://127.0.0.1:$hostPort/mcp；匿名返回 401，客户端仍须个人 Key。"
} catch {
    if ($createdContainer) {
        & docker stop --timeout 20 $createdContainer | Out-Null
        if ($LASTEXITCODE -ne 0) { Write-Warning '本次新建 MCP 容器未能确认停止，请人工核对。' }
    }
    throw
} finally {
    $env:MCP_CONTAINER_GATEWAY = $previousGateway
    if ($null -eq $previousHostPort) { Remove-Item Env:MCP_HOST_PORT -ErrorAction SilentlyContinue } else { $env:MCP_HOST_PORT = $previousHostPort }
    $lock.Dispose()
}
