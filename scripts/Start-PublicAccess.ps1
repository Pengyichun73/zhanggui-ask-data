param([switch]$Build, [switch]$RebuildDependencies, [switch]$ForSetup, [ValidateSet('http2', 'quic', 'auto')][string]$TunnelProtocol = 'http2')
. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$manifest = Get-Content -LiteralPath (Join-Path $script:ZhangguiRuntime 'deployment.json') -Raw -Encoding UTF8 | ConvertFrom-Json -Depth 50
if (-not $manifest.infrastructureConfigured -or (-not $manifest.ready -and -not $ForSetup)) { throw '公网接入尚未完成验收；首次准备使用 -ForSetup，验收结果不能自动继承。' }
$lock = [IO.File]::Open((Join-Path $script:ZhangguiRuntime 'lifecycle.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
$created = [Collections.Generic.List[object]]::new()
$attempt = [guid]::NewGuid().ToString('N')
$inventoryCaptured = $false
$middlewareAttempted = $false
$compose = Get-ZhangguiCompose
$node = (Get-Command node.exe).Source
$originScript = Join-Path $PSScriptRoot 'public-access/origin.mjs'
$originConfig = Join-Path $script:ZhangguiRuntime 'origin.json'
$connector = Join-Path $script:ZhangguiRuntime 'cloudflared.exe'
$token = Join-Path $script:ZhangguiRuntime 'tunnel-token.txt'
$before = @()
Push-Location $script:ZhangguiRoot
try {
    foreach ($required in @($connector, $token, $originConfig)) { if (-not (Test-Path -LiteralPath $required)) { throw '缺少本项目私有入口配置或既有连接器。' } }
    & docker info --format '{{.ServerVersion}}' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Docker 引擎不可用，请先启动现有 Docker Desktop。' }
    $before = @(& docker ps -q --filter 'label=com.docker.compose.project=zhanggui-offline')
    if ($LASTEXITCODE -ne 0) { throw '无法识别本项目容器。' }
    $inventoryCaptured = $true
    if ($before.Count -gt 0) {
        $mode = & docker @compose exec -T api python -c "from zhanggui.core.config import Settings; print(Settings().environment)" 2>$null
        if ($LASTEXITCODE -ne 0 -or $mode -ne 'production') { throw '本项目已有其他模式的进程；请先按项目范围停止，再切换公网模式。' }
    }
    $fingerprints = Invoke-ZhangguiOperation -Action fingerprint
    $releasePath = Join-Path $script:ZhangguiRuntime 'release.json'
    $release = $null
    if (Test-Path -LiteralPath $releasePath) {
        try { $release = Get-Content -LiteralPath $releasePath -Raw -Encoding UTF8 | ConvertFrom-Json -Depth 20 } catch { throw '公网发布记录不可读取，不能判断入口版本。' }
    }
    if ($null -ne $release -and $release.PSObject.Properties['originFingerprint'] -and $release.originFingerprint) {
        if ($release.originFingerprint -ne $fingerprints.origin) { throw '公网入口源码已变化，请先重新配置并发布 Worker/Origin；前端源码变化本身不会阻塞启动。' }
    } elseif ($manifest.stackFingerprint -ne $fingerprints.public) {
        throw '缺少可拆分的公网发布指纹，且当前源码已变化；请先运行 Configure-PublicAccess.ps1 完成一次指纹迁移。'
    }
    if (-not $Build) {
        $stamp = Get-Content -LiteralPath (Join-Path $script:ZhangguiRuntime 'backend-build.json') -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json
        if ($stamp.fingerprint -ne $fingerprints.backend) { throw '镜像与当前源码不匹配，请显式使用 -Build。' }
        foreach ($image in @('zhanggui-backend:local', 'zhanggui-ssh-tunnel:local')) {
            $imageId = & docker image inspect $image --format '{{.Id}}'
            if ($LASTEXITCODE -ne 0 -or $imageId -ne $stamp.images.$image) { throw '应用镜像已变更，请显式使用 -Build。' }
        }
    } else {
        if ($RebuildDependencies) {
            & docker @compose build --build-arg "APP_REVISION=source:$($fingerprints.backend)" api
        } else {
            $baseImageId = & docker image inspect zhanggui-backend:local --format '{{.Id}}'
            if ($LASTEXITCODE -ne 0) { throw '缺少既有后端依赖镜像；首次安装需显式 -Build -RebuildDependencies。' }
            $manifestHash = & docker run --rm --network none --entrypoint python $baseImageId -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('/app/backend/pyproject.toml').read_text().replace('\r\n','\n').encode()).hexdigest())"
            if ($LASTEXITCODE -ne 0) { throw '无法读取既有镜像依赖清单。' }
            $manifestText = [IO.File]::ReadAllText((Join-Path $script:ZhangguiRoot 'backend/pyproject.toml')).Replace("`r`n", "`n")
            $expectedHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($manifestText))).ToLowerInvariant()
            if ($manifestHash -ne $expectedHash) { throw '依赖清单已变化；需要审查后显式 -Build -RebuildDependencies，未自动重新安装。' }
            $baseTag = 'zhanggui-backend:dependency-base'
            & docker tag $baseImageId $baseTag
            if ($LASTEXITCODE -ne 0) { throw '无法固定本次依赖镜像。' }
            & docker build --network none --build-arg "BASE_IMAGE=$baseTag" --build-arg "APP_REVISION=source:$($fingerprints.backend)" -t zhanggui-backend:local `
                -f (Join-Path $script:ZhangguiRoot 'backend/Dockerfile.application-update') (Join-Path $script:ZhangguiRoot 'backend')
        }
        if ($LASTEXITCODE -ne 0) { throw '应用或 SSH 镜像构建失败。' }
        & docker @compose build tunnel
        if ($LASTEXITCODE -ne 0) { throw 'SSH 镜像构建失败。' }
        $images = @{}
        foreach ($image in @('zhanggui-backend:local', 'zhanggui-ssh-tunnel:local')) {
            $images[$image] = & docker image inspect $image --format '{{.Id}}'
            if ($LASTEXITCODE -ne 0) { throw '无法记录本次构建镜像。' }
        }
        @{ fingerprint = $fingerprints.backend; images = $images } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $script:ZhangguiRuntime 'backend-build.json') -Encoding UTF8
        & (Join-Path $PSScriptRoot 'clean-application-images.ps1') -Apply
    }
    $connection = Invoke-ZhangguiOperation -Action resolve -Options @('--start-if-stopped')
    $middlewareAttempted = $true
    $null = Invoke-ZhangguiOperation -Action middleware-start -Options @('--attempt', $attempt)
    & docker @compose up -d --no-build --pull never --wait --wait-timeout 120 tunnel api
    if ($LASTEXITCODE -ne 0) { throw 'SSH 或 API 未就绪。' }
    $null = Invoke-ZhangguiOperation -Action connections-ready
    & docker @compose up -d --no-build --pull never worker
    if ($LASTEXITCODE -ne 0) { throw '业务 Worker 未启动。' }
    $listener = @(Get-NetTCPConnection -LocalPort 19590 -State Listen -ErrorAction SilentlyContinue)
    $owned = @(Get-ZhangguiProcesses -Executable $node -Identity @($originScript, $originConfig))
    if ($listener.Count -gt 0 -and ($owned.Count -ne 1 -or $listener[0].OwningProcess -ne $owned[0].ProcessId)) { throw '受限代理端口被其他进程占用。' }
    $process = Start-ZhangguiProcess -Name origin -Executable $node -Arguments @($originScript, '--config', $originConfig) -Identity @($originScript, $originConfig)
    if ($process.Created) { $created.Add($process) }
    $deadline = (Get-Date).AddSeconds(15)
    do {
        $ready = $null
        try { $ready = Invoke-RestMethod -Uri 'http://127.0.0.1:19590/_ops/ready' -TimeoutSec 2 } catch { }
        if ($ready) { if ($ready.fingerprint -ne $fingerprints.origin) { throw '受限代理版本或配置已变化，请先显式停止入口。' }; break }
        if ((Get-Date) -gt $deadline) { throw '受限代理未就绪。' }
        Start-Sleep -Milliseconds 300
    } while ($true)
    $process = Start-ZhangguiProcess -Name cloudflared -Executable $connector -Arguments @('tunnel', '--no-autoupdate', '--protocol', $TunnelProtocol, '--metrics', '127.0.0.1:19591', 'run', '--token-file', $token) -Identity @($token)
    if ($process.Created) { $created.Add($process) }
    $deadline = (Get-Date).AddSeconds(60)
    do {
        if (-not (Get-Process -Id $process.Id -ErrorAction SilentlyContinue)) { throw 'Tunnel 连接器已退出。' }
        $metrics = Get-NetTCPConnection -LocalPort 19591 -State Listen -OwningProcess $process.Id -ErrorAction SilentlyContinue
        if ($metrics) {
            try { $ready = Invoke-WebRequest -Uri 'http://127.0.0.1:19591/ready' -TimeoutSec 2; if ($ready.StatusCode -eq 200) { Write-Output "受邀入口已连接：https://$($manifest.publicHost)；这不代表业务验收已通过。"; return } } catch { }
        }
        Start-Sleep -Seconds 1
    } while ((Get-Date) -lt $deadline)
    throw 'Tunnel 连接器未在规定时间内就绪。'
} catch {
    for ($cleanupIndex = $created.Count - 1; $cleanupIndex -ge 0; $cleanupIndex--) {
        $process = $created[$cleanupIndex]
        Stop-ZhangguiProcess -Name $process.Name -Executable $process.Executable -Identity $process.Identity
    }
    if ($inventoryCaptured) {
        $current = @(& docker ps -q --filter 'label=com.docker.compose.project=zhanggui-offline')
        if ($LASTEXITCODE -eq 0) { foreach ($identifier in $current) { if ($identifier -and $identifier -notin $before) { & docker stop --timeout 30 $identifier | Out-Null; if ($LASTEXITCODE -ne 0) { Write-Warning "本次创建的容器停止失败：$identifier" } } } }
    }
    if ($middlewareAttempted) { try { $null = Invoke-ZhangguiOperation -Action middleware-rollback -Options @('--attempt', $attempt) } catch { Write-Warning '本次启动的云端中间件未能完成回收，请查看运行记录。' } }
    Write-Warning '仅回收本次创建的进程与容器；ECS 不自动停机，既有进程与其他项目不受清理。'
    throw
} finally { $lock.Dispose(); Pop-Location }
