param([switch]$StartIfStopped)
. (Join-Path $PSScriptRoot 'Zhanggui-Cloud.ps1')
$options = if ($StartIfStopped) { @('--start-if-stopped') } else { @() }
Invoke-ZhangguiOperation -Action resolve -Options $options
