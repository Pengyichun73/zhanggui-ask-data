$ErrorActionPreference = 'Stop'
$script:ZhangguiRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$script:ZhangguiRuntime = Join-Path $script:ZhangguiRoot '.deploy/public-access'

function Invoke-ZhangguiOperation {
    param([string]$Action, [string[]]$Options = @())
    $output = & node (Join-Path $PSScriptRoot 'public-access/operations.mjs') $Action @Options
    if ($LASTEXITCODE -ne 0) { throw "项目操作失败：$Action；未回退缓存连接。" }
    return ($output -join "`n") | ConvertFrom-Json -Depth 50
}

function Get-ZhangguiCompose {
    return @('compose', '--project-name', 'zhanggui-offline', '--env-file', (Join-Path $script:ZhangguiRoot '.env'),
        '--env-file', (Join-Path $script:ZhangguiRuntime 'runtime.env'),
        '-f', (Join-Path $script:ZhangguiRoot 'docker-compose.local.yml'),
        '-f', (Join-Path $script:ZhangguiRoot 'docker-compose.public.yml'))
}

function Get-ZhangguiProcesses {
    param([string]$Executable, [string[]]$Identity)
    $name = [IO.Path]::GetFileName($Executable)
    return @(Get-CimInstance Win32_Process -Filter "Name = '$name'" | Where-Object {
        $candidate = $_
        $candidate.ExecutablePath -eq $Executable -and $candidate.CommandLine -and
        @($Identity | Where-Object { -not $candidate.CommandLine.Contains($_) }).Count -eq 0
    })
}

function Stop-ZhangguiProcess {
    param([string]$Name, [string]$Executable, [string[]]$Identity)
    $pidPath = Join-Path $script:ZhangguiRuntime "$Name.pid"
    if (Test-Path -LiteralPath $pidPath) {
        $recordedId = [int](Get-Content -LiteralPath $pidPath -Raw)
        $recorded = Get-CimInstance Win32_Process -Filter "ProcessId = $recordedId" -ErrorAction SilentlyContinue
        if ($recorded -and ($recorded.ExecutablePath -ne $Executable -or
            @($Identity | Where-Object { -not $recorded.CommandLine.Contains($_) }).Count -gt 0)) {
            throw "$Name 的 PID 已被其他进程使用，未停止该进程。"
        }
    }
    foreach ($process in @(Get-ZhangguiProcesses -Executable $Executable -Identity $Identity)) {
        Stop-Process -Id $process.ProcessId
        Wait-Process -Id $process.ProcessId -Timeout 10 -ErrorAction SilentlyContinue
    }
    if (@(Get-ZhangguiProcesses -Executable $Executable -Identity $Identity).Count -gt 0) { throw "无法确认 $Name 已停止。" }
    if (Test-Path -LiteralPath $pidPath) { Remove-Item -LiteralPath $pidPath }
}

function Start-ZhangguiProcess {
    param([string]$Name, [string]$Executable, [string[]]$Arguments, [string[]]$Identity)
    $existing = @(Get-ZhangguiProcesses -Executable $Executable -Identity $Identity)
    if ($existing.Count -gt 1) { throw "$Name 存在重复进程，请先停止本项目公网入口。" }
    if ($existing.Count -eq 1) {
        if (@($Arguments | Where-Object { -not $existing[0].CommandLine.Contains($_) }).Count -gt 0) {
            throw "$Name 的启动参数已变化，请先显式停止入口。"
        }
        Set-Content -LiteralPath (Join-Path $script:ZhangguiRuntime "$Name.pid") -Value $existing[0].ProcessId -Encoding ASCII
        return @{ Created = $false; Id = $existing[0].ProcessId; Name = $Name; Executable = $Executable; Identity = $Identity }
    }
    $argumentLine = ($Arguments | ForEach-Object { '"' + $_.Replace('"', '\"') + '"' }) -join ' '
    $process = Start-Process -FilePath $Executable -ArgumentList $argumentLine -WorkingDirectory $script:ZhangguiRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $script:ZhangguiRuntime "$Name.stdout.log") -RedirectStandardError (Join-Path $script:ZhangguiRuntime "$Name.stderr.log")
    Set-Content -LiteralPath (Join-Path $script:ZhangguiRuntime "$Name.pid") -Value $process.Id -Encoding ASCII
    return @{ Created = $true; Id = $process.Id; Name = $Name; Executable = $Executable; Identity = $Identity }
}
