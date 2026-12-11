param([switch]$Apply)
$ErrorActionPreference = 'Stop'
$protected = @('zhanggui-backend:local', 'zhanggui-backend:dependency-base', 'zhanggui-frontend:local')
$containers = @(& docker ps -aq)
if ($LASTEXITCODE -ne 0) { throw '无法读取容器引用，未清理镜像。' }
$usedIds = @()
if ($containers.Count -gt 0) {
    $usedIds = @(& docker container inspect @containers --format '{{.Image}}')
    if ($LASTEXITCODE -ne 0) { throw '无法核对容器引用，未清理镜像。' }
}
$rows = @(& docker image ls --no-trunc --format '{{json .}}' --filter 'reference=zhanggui-backend:*' --filter 'reference=zhanggui-frontend:*')
if ($LASTEXITCODE -ne 0) { throw '无法读取项目镜像。' }
foreach ($row in $rows) {
    $image = $row | ConvertFrom-Json
    $tag = "$($image.Repository):$($image.Tag)"
    if ($tag -in $protected -or $image.ID -in $usedIds) { continue }
    if (-not $Apply) { Write-Output "待清理：$tag"; continue }
    $current = @(& docker ps -aq)
    if ($LASTEXITCODE -ne 0) { throw '无法重新核对容器引用。' }
    if ($current.Count -gt 0) {
        $references = @(& docker container inspect @current --format '{{.Image}}')
        if ($LASTEXITCODE -ne 0) { throw '无法重新核对容器镜像。' }
        if ($image.ID -in $references) { continue }
    }
    & docker image rm $tag
    if ($LASTEXITCODE -ne 0) { Write-Warning "未删除 $tag；保留镜像，不强制清理。" }
}
