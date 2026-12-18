param([string[]]$InvitedEmails, [string]$CloudflaredPath)
. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
New-Item -ItemType Directory -Path $script:ZhangguiRuntime -Force | Out-Null
$configurationLock = [IO.File]::Open((Join-Path $script:ZhangguiRuntime 'lifecycle.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
try {
& icacls $script:ZhangguiRuntime '/inheritance:r' '/grant:r' "*$($identity):(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) { throw '无法限制公网私有配置目录访问权限。' }
$manifestPath = Join-Path $script:ZhangguiRuntime 'deployment.json'
if (-not (Test-Path -LiteralPath $manifestPath)) { throw '本项目云资源绑定文件缺失，请从私有备份恢复或重新只读核实，不能自动猜测资源标识。' }
if ($InvitedEmails) {
    if (@($InvitedEmails | Where-Object { $_ -notmatch '^[^\s@]+@[^\s@]+$' }).Count -gt 0) { throw '受邀邮箱格式不正确。' }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json -Depth 50
    $manifest.invitedEmails = @($InvitedEmails | Sort-Object -Unique)
    $temporary = "$manifestPath.$([guid]::NewGuid().ToString('N')).tmp"
    [IO.File]::WriteAllText($temporary, ($manifest | ConvertTo-Json -Depth 50), [Text.UTF8Encoding]::new($false))
    [IO.File]::Move($temporary, $manifestPath, $true)
}
$connector = Join-Path $script:ZhangguiRuntime 'cloudflared.exe'
if (-not (Test-Path -LiteralPath $connector)) {
    if (-not $CloudflaredPath) { $CloudflaredPath = (Get-Command cloudflared.exe -ErrorAction SilentlyContinue).Source }
    if (-not $CloudflaredPath -or -not (Test-Path -LiteralPath $CloudflaredPath)) { throw '请用 -CloudflaredPath 指定现有 cloudflared.exe；不会自动下载安装。' }
    Copy-Item -LiteralPath $CloudflaredPath -Destination $connector
    if ((Get-FileHash -LiteralPath $connector).Hash -ne (Get-FileHash -LiteralPath $CloudflaredPath).Hash) { throw '连接器复制哈希不一致。' }
}
$previous = @{}
foreach ($name in @('HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY')) { $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
try {
    $settings = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
    if ($settings.ProxyEnable -eq 1 -and $settings.ProxyServer) {
        $proxies = @{}
        if ($settings.ProxyServer.Contains('=')) {
            foreach ($entry in ($settings.ProxyServer -split ';')) { $pair = $entry -split '=', 2; if ($pair.Count -eq 2) { $proxies[$pair[0]] = $pair[1] } }
        } else { $proxies.http = $settings.ProxyServer; $proxies.https = $settings.ProxyServer }
        if (-not $env:HTTP_PROXY -and $proxies.http) { $env:HTTP_PROXY = "http://$($proxies.http)" }
        if (-not $env:HTTPS_PROXY -and $proxies.https) { $env:HTTPS_PROXY = "http://$($proxies.https)" }
    }
    $env:NO_PROXY = (@($env:NO_PROXY, '127.0.0.1', 'localhost', '::1') | Where-Object { $_ }) -join ','
    & node --use-env-proxy (Join-Path $PSScriptRoot 'public-access/configure.mjs')
    if ($LASTEXITCODE -ne 0) { throw '公网配置尚未完成，已保存进度；请按失败层恢复，不要重新创建资源。' }
    $currentFingerprints = Invoke-ZhangguiOperation -Action fingerprint
    $releasePath = Join-Path $script:ZhangguiRuntime 'release.json'
    if (Test-Path -LiteralPath $releasePath) {
        $release = Get-Content -LiteralPath $releasePath -Raw -Encoding UTF8 | ConvertFrom-Json -Depth 30
    } else {
        $release = [pscustomobject]@{}
    }
    $release.originFingerprint = $currentFingerprints.origin
    $release.backendFingerprint = $currentFingerprints.backend
    $release.publicFingerprint = $currentFingerprints.public
    $release.source = 'configured_current_source'
    $release.ready = $false
    $release.updatedAt = [DateTime]::UtcNow.ToString('O')
    $release | ConvertTo-Json -Depth 30 | Set-Content -LiteralPath $releasePath -Encoding UTF8
} finally { foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') } }
} finally { $configurationLock.Dispose() }
