param(
    [Parameter(Mandatory = $true)][string]$RequestPath,
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [int]$TimeoutSeconds = 300
)

$ErrorActionPreference = 'Stop'
$endpoint = 'https://stitch.googleapis.com/mcp'
$apiKey = [Environment]::GetEnvironmentVariable('STITCH_API_KEY', 'Process')
$keySource = 'process'
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    $apiKey = [Environment]::GetEnvironmentVariable('STITCH_API_KEY', 'User')
    $keySource = 'user'
}
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    throw 'STITCH_API_KEY is unavailable in the process and user environments.'
}
$requestText = Get-Content -LiteralPath $RequestPath -Encoding UTF8 -Raw
$request = $requestText | ConvertFrom-Json
if ($request.method -notin @('tools/list', 'tools/call')) {
    throw 'Only official MCP tool discovery and calls are supported.'
}
try {
    $response = Invoke-WebRequest -Uri $endpoint -Method Post -Headers @{
        'X-Goog-Api-Key' = $apiKey
        Accept = 'application/json, text/event-stream'
    } -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($requestText)) -TimeoutSec $TimeoutSeconds -SkipHttpErrorCheck
    $safeContent = $response.Content.Replace($apiKey, '[REDACTED]')
    if ($safeContent.TrimStart().StartsWith('{')) {
        $body = $safeContent | ConvertFrom-Json
    } else {
        $body = $null
        foreach ($eventLine in ($safeContent -split "`n")) {
            if ($eventLine -match '^data:\s*(\{.*)$') {
                $candidate = $Matches[1] | ConvertFrom-Json
                if ($candidate.id -eq $request.id) { $body = $candidate }
            }
        }
        if ($null -eq $body) { throw 'No matching JSON-RPC response was returned.' }
    }
    $record = [ordered]@{
        endpoint = $endpoint
        transport = 'direct_official_mcp'
        keySource = $keySource
        tool = $request.params.name
        httpStatus = [int]$response.StatusCode
        rpcError = [bool]$body.error
        toolBusinessError = [bool]$body.result.isError
        body = $body
    }
    $outputAbsolute = [IO.Path]::GetFullPath($OutputPath)
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($outputAbsolute)) | Out-Null
    [IO.File]::WriteAllText($outputAbsolute, ($record | ConvertTo-Json -Depth 70), [Text.UTF8Encoding]::new($false))
    $record.Remove('body')
    $record | ConvertTo-Json -Compress
    if ($response.StatusCode -ge 400 -or $body.error -or $body.result.isError) { exit 1 }
} catch {
    $safeMessage = $_.Exception.Message.Replace($apiKey, '[REDACTED]')
    Write-Error "Official Stitch MCP transport failure: $safeMessage"
    exit 1
}
