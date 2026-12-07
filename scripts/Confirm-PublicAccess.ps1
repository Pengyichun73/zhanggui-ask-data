param([Parameter(Mandatory)][string]$EvidencePath)
. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$confirmationLock = [IO.File]::Open((Join-Path $script:ZhangguiRuntime 'lifecycle.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
try {
$manifestPath = Join-Path $script:ZhangguiRuntime 'deployment.json'
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json -Depth 50
$evidence = Get-Content -LiteralPath $EvidencePath -Raw -Encoding UTF8 | ConvertFrom-Json -Depth 50
$fingerprints = Invoke-ZhangguiOperation -Action fingerprint
if (-not $manifest.infrastructureConfigured -or $manifest.stackFingerprint -ne $fingerprints.public -or
    $evidence.stackFingerprint -ne $fingerprints.public -or $evidence.vercelDeploymentId -ne $manifest.vercelDeploymentId) {
    throw '验收记录与当前发布、源码或构建配置不匹配。'
}
& node (Join-Path $PSScriptRoot 'public-access/acceptance.mjs') $EvidencePath $fingerprints.public $manifest.vercelDeploymentId
if ($LASTEXITCODE -ne 0) { throw '当前版本公网验收尚未完成，未修改 ready。' }
$savedEvidence = Join-Path $script:ZhangguiRuntime 'acceptance.json'
if ([IO.Path]::GetFullPath($EvidencePath) -ne [IO.Path]::GetFullPath($savedEvidence)) { Copy-Item -LiteralPath $EvidencePath -Destination $savedEvidence }
$manifest.ready = $true
$temporary = "$manifestPath.$([guid]::NewGuid().ToString('N')).tmp"
[IO.File]::WriteAllText($temporary, ($manifest | ConvertTo-Json -Depth 50), [Text.UTF8Encoding]::new($false))
[IO.File]::Move($temporary, $manifestPath, $true)
Write-Output '已登记本版本实际验收记录；此命令不执行测试，也不替代验收证据。'
} finally { $confirmationLock.Dispose() }
