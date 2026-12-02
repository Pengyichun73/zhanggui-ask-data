param([Parameter(Mandatory = $true)][ValidateSet('K01', 'T01')][string]$ScreenCode)

$ErrorActionPreference = 'Stop'
$designRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$responsePath = Join-Path $designRoot "stitch/responses/generate-$ScreenCode.json"
$response = Get-Content -LiteralPath $responsePath -Raw -Encoding UTF8 | ConvertFrom-Json
$payload = $response.result.structuredContent
if (-not $payload) {
    foreach ($content in $response.result.content) {
        if ($content.type -eq 'text') {
            try { $payload = $content.text | ConvertFrom-Json } catch {}
        }
    }
}
$screens = @($payload.outputComponents | ForEach-Object { $_.design.screens }) | Where-Object { $null -ne $_ }
if (-not $screens) { throw 'No generated screen; recover the original operation before resubmitting.' }
$entries = @()
foreach ($screen in $screens) {
    $screenId = if ($screen.id) { $screen.id } else { ($screen.name -split '/')[-1] }
    $entry = [ordered]@{ code = $ScreenCode; screenId = $screenId; name = $screen.name; title = $screen.title; width = $screen.width; height = $screen.height }
    foreach ($assetType in @('htmlCode', 'screenshot')) {
        $resource = $screen.$assetType.name
        if (-not $resource.StartsWith('projects/820785472956709728/files/')) { throw 'Unexpected asset resource.' }
        $requestPath = Join-Path $designRoot "stitch/requests/typography-download-$ScreenCode-$assetType.json"
        $assetResponsePath = Join-Path $designRoot "stitch/responses/typography-download-$ScreenCode-$assetType.json"
        $request = @{ jsonrpc = '2.0'; id = "typography-download-$ScreenCode-$assetType"; method = 'tools/call'; params = @{ name = 'google-stitch__download_file'; arguments = @{ name = $resource } } }
        [IO.File]::WriteAllText($requestPath, ($request | ConvertTo-Json -Depth 10), [Text.UTF8Encoding]::new($false))
        & (Join-Path $PSScriptRoot 'invoke-design-hub.ps1') -RequestPath $requestPath -OutputPath $assetResponsePath -TimeoutSeconds 90
        $assetResponse = Get-Content -LiteralPath $assetResponsePath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($assetResponse.error -or $assetResponse.result.isError) { throw 'Design asset download failed.' }
        $asset = $assetResponse.result.structuredContent
        if (-not $asset) {
            foreach ($content in $assetResponse.result.content) {
                if ($content.type -eq 'text') { try { $asset = $content.text | ConvertFrom-Json } catch {} }
            }
        }
        $extension = if ($assetType -eq 'htmlCode') { 'html' } else { 'png' }
        $localPath = Join-Path $designRoot "stitch/screens/$ScreenCode-$screenId.$extension"
        if ($assetType -eq 'htmlCode' -and $null -ne $asset.html) {
            [IO.File]::WriteAllText($localPath, $asset.html, [Text.UTF8Encoding]::new($false))
        } elseif ($assetType -eq 'screenshot' -and $asset.image) {
            [IO.File]::WriteAllBytes($localPath, [Convert]::FromBase64String($asset.image))
        } else { throw 'Unexpected asset response envelope.' }
        $entry[$assetType] = "stitch/screens/$ScreenCode-$screenId.$extension"
        $entry["${assetType}Sha256"] = (Get-FileHash -LiteralPath $localPath -Algorithm SHA256).Hash
    }
    $entries += [pscustomobject]$entry
}
[IO.File]::WriteAllText((Join-Path $designRoot "stitch/$ScreenCode.json"), (ConvertTo-Json -InputObject @($entries) -Depth 15), [Text.UTF8Encoding]::new($false))
$entries | ConvertTo-Json -Depth 15
foreach ($component in $payload.outputComponents) {
    if ($component.text) { Write-Output $component.text }
    if ($component.suggestion) { Write-Output $component.suggestion }
}
