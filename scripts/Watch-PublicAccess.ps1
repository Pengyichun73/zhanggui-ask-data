param([switch]$Once)
. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$watchLock = [IO.File]::Open((Join-Path $script:ZhangguiRuntime 'watch.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
$node = (Get-Command node.exe).Source
$originScript = Join-Path $PSScriptRoot 'public-access/origin.mjs'
$originConfig = Join-Path $script:ZhangguiRuntime 'origin.json'
$connector = Join-Path $script:ZhangguiRuntime 'cloudflared.exe'
$token = Join-Path $script:ZhangguiRuntime 'tunnel-token.txt'
try {
    foreach ($required in @($originScript, $originConfig, $connector, $token)) {
        if (-not (Test-Path -LiteralPath $required)) { throw '缺少既有公网入口配置，未创建新配置。' }
    }
    do {
        try {
            $lifecycleLock = $null
            try {
                $lockPath = Join-Path $script:ZhangguiRuntime 'lifecycle.lock'
                $lifecycleLock = [IO.File]::Open($lockPath, [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
                $owned = @(Get-ZhangguiProcesses -Executable $node -Identity @($originScript, $originConfig))
                $listeners = @(Get-NetTCPConnection -LocalPort 19590 -State Listen -ErrorAction SilentlyContinue)
                if ($listeners.Count -gt 0 -and ($owned.Count -ne 1 -or @($listeners | Where-Object { $_.OwningProcess -ne $owned[0].ProcessId }).Count -gt 0)) {
                    throw '回源端口由其他进程占用，未接管。'
                }
                $null = Start-ZhangguiProcess -Name origin -Executable $node -Arguments @($originScript, '--config', $originConfig) -Identity @($originScript, $originConfig)
                $null = Invoke-RestMethod -Uri 'http://127.0.0.1:19590/_ops/ready' -TimeoutSec 3
                $null = Start-ZhangguiProcess -Name cloudflared -Executable $connector -Arguments @('tunnel', '--no-autoupdate', '--protocol', 'http2', '--metrics', '127.0.0.1:19591', 'run', '--token-file', $token) -Identity @($token)
            } finally {
                if ($lifecycleLock) { $lifecycleLock.Dispose() }
            }
        } catch {
            Write-Warning "入口守护本轮未完成：$($_.Exception.Message)"
            if ($Once) { throw }
        }
        if (-not $Once) { Start-Sleep -Seconds 15 }
    } while (-not $Once)
} finally { $watchLock.Dispose() }
