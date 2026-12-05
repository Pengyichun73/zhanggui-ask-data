param([ValidateRange(1, 10000)][int]$Limit = 1)

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonPath = Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
Push-Location $projectRoot
try {
    $previousEncoding = $env:PYTHONIOENCODING
    $env:PYTHONIOENCODING = 'utf-8'
    if (!(Test-Path -LiteralPath $pythonPath -PathType Leaf)) { throw '请先准备 backend/.venv Python 环境。' }
    $running = & docker compose --env-file .env -f docker-compose.local.yml --profile ingest ps --status running -q knowledge-ingest
    if ($LASTEXITCODE -ne 0) { throw '无法检查入库容器状态。' }
    if ($running) { throw '请先停止入库容器，再更新批准清单。' }
    $configuration = & $pythonPath -c "import json,os; from zhanggui.core.config import load_settings; settings=load_settings(); print(json.dumps({'source':os.getenv('KNOWLEDGE_SOURCE_HOST_DIR',''),'batch':os.getenv('KNOWLEDGE_BATCH_HOST_DIR','./.deploy/ingestion'),'manifest':settings.knowledge_ingest_manifest,'max_pdf_mb':settings.knowledge_max_pdf_mb,'chars':settings.knowledge_chunk_chars,'overlap':settings.knowledge_chunk_overlap,'ocr_enabled':settings.knowledge_ocr_enabled}))"
    if ($LASTEXITCODE -ne 0) { throw '无法读取入库预检配置。' }
    $configuration = $configuration | ConvertFrom-Json
    $sourceDir = $configuration.source
    if (!$sourceDir -or !(Test-Path -LiteralPath $sourceDir -PathType Container)) { throw 'PDF 来源目录不可用。' }
    $sourceDir = (Resolve-Path -LiteralPath $sourceDir).Path
    if (!$configuration.manifest.StartsWith('/run/ingestion/')) { throw '清单路径必须位于 /run/ingestion/ 挂载目录内。' }
    $destination = [IO.Path]::GetFullPath([IO.Path]::Combine($projectRoot, [string]$configuration.batch))
    $target = [IO.Path]::GetFullPath((Join-Path $destination $configuration.manifest.Substring('/run/ingestion/'.Length)))
    if (!$target.StartsWith($destination.TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw '清单路径越过批次目录。' }
    $ocrArgs = @()
    if ($configuration.ocr_enabled) { $ocrArgs += '--allow-ocr' }
    $manifest = & docker run --rm --network none --read-only --tmpfs /tmp:size=128m --mount "type=bind,source=$sourceDir,target=/source,readonly" --entrypoint python zhanggui-backend:local -m zhanggui.knowledge.ingestion.preflight --limit $Limit --max-pdf-mb $configuration.max_pdf_mb --chunk-chars $configuration.chars --chunk-overlap $configuration.overlap @ocrArgs
    if ($LASTEXITCODE -ne 0) { throw '本机离线预检失败，未更新批次清单。' }
    $parsed = $manifest | ConvertFrom-Json
    if (@($parsed.files | Where-Object status -eq 'ready').Count -eq 0) { throw '没有预检通过的 PDF，未更新批次清单。' }
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($target))
    if (Test-Path -LiteralPath $target) {
        Copy-Item -LiteralPath $target -Destination (Join-Path $destination ('manifest-' + [DateTime]::UtcNow.ToString('yyyyMMddHHmmssfffffff') + '.json'))
    }
    [IO.File]::WriteAllText($target, ($manifest -join "`n"), [Text.UTF8Encoding]::new($false))
    $parsed.files | Group-Object status | Select-Object Name,Count | Format-Table
    Write-Output "仅生成本机批次清单：$target；未开启入库。"
} finally {
    $env:PYTHONIOENCODING = $previousEncoding
    Pop-Location
}
