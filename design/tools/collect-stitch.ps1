param(
    [Parameter(Mandatory = $true)][string]$ResponsePath,
    [Parameter(Mandatory = $true)][ValidatePattern('^(P\d{2}|S[1-6])$')][string]$PageId
)

$ErrorActionPreference = 'Stop'
$record = Get-Content -LiteralPath $ResponsePath -Encoding UTF8 -Raw | ConvertFrom-Json
$payload = $record.body.result.structuredContent
if ($null -eq $payload) {
    foreach ($content in $record.body.result.content) {
        if ($content.type -eq 'text') {
            try { $payload = $content.text | ConvertFrom-Json } catch {}
        }
    }
}
if ($null -eq $payload) { throw 'No structured screen response is available.' }
$screens = @($payload.outputComponents | ForEach-Object { $_.design.screens }) | Where-Object { $null -ne $_ }
if (!$screens) { $screens = @($payload.screens) | Where-Object { $null -ne $_ } }
if (!$screens -and $payload.name -and $payload.htmlCode) { $screens = @($payload) }
if (!$screens) { throw 'No generated screens were returned; inspect existing screens before any resubmission.' }
$screenDirectory = Join-Path $PSScriptRoot '../stitch/screens'
[IO.Directory]::CreateDirectory($screenDirectory) | Out-Null
$manifest = @()
foreach ($screen in $screens) {
    $screenId = if ($screen.id) { $screen.id } else { ($screen.name -split '/')[-1] }
    $entry = [ordered]@{ pageId = $PageId; screenId = $screenId; resource = $screen.name; title = $screen.title; width = $screen.width; height = $screen.height }
    foreach ($assetType in @('htmlCode', 'screenshot')) {
        $resourceName = $screen.$assetType.name
        if (!$resourceName) { continue }
        $projectResource = ($screen.name -split '/screens/')[0]
        if (!$projectResource -or !$resourceName.StartsWith("$projectResource/files/")) { throw 'Unexpected design asset resource.' }
        $extension = if ($assetType -eq 'htmlCode') { 'html' } else { 'png' }
        $fileName = "$PageId-$screenId.$extension"
        $assetPath = Join-Path $screenDirectory $fileName
        $requestPath = Join-Path $PSScriptRoot "../stitch/requests/download-$PageId-$assetType.json"
        $downloadPath = Join-Path $PSScriptRoot "../stitch/responses/download-$PageId-$assetType.json"
        $request = @{ jsonrpc = '2.0'; id = "download-$PageId-$assetType"; method = 'tools/call'; params = @{ name = 'download_file'; arguments = @{ name = $resourceName } } }
        [IO.File]::WriteAllText($requestPath, ($request | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))
        & (Join-Path $PSScriptRoot 'invoke-stitch.ps1') -RequestPath $requestPath -OutputPath $downloadPath -TimeoutSeconds 90
        $download = Get-Content -LiteralPath $downloadPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($download.httpStatus -ge 400 -or $download.rpcError -or $download.toolBusinessError) { throw "Asset download failed for $PageId $assetType." }
        $asset = $download.body.result.structuredContent
        if ($null -eq $asset) {
            foreach ($content in $download.body.result.content) {
                if ($content.type -eq 'text') { try { $asset = $content.text | ConvertFrom-Json } catch {} }
            }
        }
        if ($assetType -eq 'htmlCode' -and $null -ne $asset.html) {
            [IO.File]::WriteAllText($assetPath, $asset.html, [Text.UTF8Encoding]::new($false))
        } elseif ($assetType -eq 'screenshot' -and $asset.image) {
            [IO.File]::WriteAllBytes($assetPath, [Convert]::FromBase64String($asset.image))
        } else {
            throw 'Unexpected download_file response; no output was replaced.'
        }
        $entry[$assetType] = "screens/$fileName"
    }
    $manifest += [pscustomobject]$entry
}
$manifestPath = Join-Path $PSScriptRoot "../stitch/$PageId.json"
[IO.File]::WriteAllText($manifestPath, (ConvertTo-Json -InputObject @($manifest) -Depth 12), [Text.UTF8Encoding]::new($false))
$manifest | ConvertTo-Json -Depth 12
foreach ($component in $payload.outputComponents) {
    if ($component.text) { Write-Output $component.text }
    if ($component.suggestion) { Write-Output ("Stitch suggestion: " + $component.suggestion) }
}
