param([switch]$LocalDependencies, [switch]$CloudMiddleware)
. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$lock = [IO.File]::Open((Join-Path $script:ZhangguiRuntime 'lifecycle.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
try {
    $connector = Join-Path $script:ZhangguiRuntime 'cloudflared.exe'
    $token = Join-Path $script:ZhangguiRuntime 'tunnel-token.txt'
    Stop-ZhangguiProcess -Name cloudflared -Executable $connector -Identity @($token)
    Stop-ZhangguiProcess -Name origin -Executable (Get-Command node.exe).Source -Identity @((Join-Path $PSScriptRoot 'public-access/origin.mjs'), (Join-Path $script:ZhangguiRuntime 'origin.json'))
    if ($LocalDependencies) {
        & (Join-Path $PSScriptRoot 'Stop-Mcp.ps1')
        $compose = Get-ZhangguiCompose
        & docker @compose stop worker api frontend tunnel
        if ($LASTEXITCODE -ne 0) { throw '无法确认本项目本机容器全部停止。' }
    }
    if ($CloudMiddleware) { $null = Invoke-ZhangguiOperation -Action resolve; $null = Invoke-ZhangguiOperation -Action middleware-stop }
    Write-Output '本项目公网入口已关闭；未停止整台 ECS、共享网关或其他项目，数据卷保留。'
} finally { $lock.Dispose() }
