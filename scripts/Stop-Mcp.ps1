. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$containerIds = @(& docker ps -aq --filter 'label=com.docker.compose.project=zhanggui-offline' --filter 'label=com.docker.compose.service=mcp')
if ($LASTEXITCODE -ne 0) { throw '无法查询本项目 MCP 容器。' }
foreach ($containerId in $containerIds) {
    & docker stop --timeout 20 $containerId
    if ($LASTEXITCODE -ne 0) { throw '无法停止本项目 MCP 容器。' }
    $running = & docker inspect --format '{{.State.Running}}' $containerId
    if ($LASTEXITCODE -ne 0 -or $running -ne 'false') { throw '无法确认 MCP 已停止。' }
}
Write-Output '本项目 MCP 已停止；凭据、数据卷及其他服务保留。'
