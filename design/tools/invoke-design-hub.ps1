param(
    [Parameter(Mandatory = $true)][string]$RequestPath,
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [int]$TimeoutSeconds = 300
)

$ErrorActionPreference = 'Stop'
$agentConfig = Get-Content -LiteralPath 'C:\Users\ASUS\.codex\config.toml' -Raw -Encoding UTF8
$hubMatch = [regex]::Match($agentConfig, '(?ms)^\[mcp_servers\.magpie\]\s*\r?\nurl\s*=\s*"([^"]+)"')
if (-not $hubMatch.Success) { throw 'Active Magpie Hub URL was not found.' }
$requestText = Get-Content -LiteralPath $RequestPath -Raw -Encoding UTF8
$request = $requestText | ConvertFrom-Json
if ($request.method -notin @('tools/list', 'tools/call')) { throw 'Unsupported JSON-RPC method.' }
$response = Invoke-RestMethod -Uri $hubMatch.Groups[1].Value -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($requestText)) -TimeoutSec $TimeoutSeconds
$outputAbsolute = [IO.Path]::GetFullPath($OutputPath)
$workspaceDesign = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')) + [IO.Path]::DirectorySeparatorChar
if (-not $outputAbsolute.StartsWith($workspaceDesign, [StringComparison]::OrdinalIgnoreCase)) { throw 'Output must remain under design/.' }
[IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($outputAbsolute)) | Out-Null
[IO.File]::WriteAllText($outputAbsolute, ($response | ConvertTo-Json -Depth 90), [Text.UTF8Encoding]::new($false))
[pscustomobject]@{tool=$request.params.name;rpcError=[bool]$response.error;toolError=[bool]$response.result.isError;output=$OutputPath} | ConvertTo-Json -Compress
if ($response.error -or $response.result.isError) { exit 1 }
