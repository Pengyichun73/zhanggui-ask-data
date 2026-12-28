[CmdletBinding()]
param(
    [string]$ContainerName = 'zhanggui-offline-api-1',
    [string]$BaseUrl = 'http://127.0.0.1:18080',
    [string]$Origin = 'http://127.0.0.1:5190'
)

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
Set-Location $projectRoot

$gatewaySecret = (& docker exec $ContainerName sh -lc 'printf %s "$TRUSTED_GATEWAY_SECRET"').Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($gatewaySecret)) {
    throw '无法从 API 容器读取可信网关密钥。'
}

$securePassword = Read-Host '输入 admin 密码' -AsSecureString
$passwordPointer = [IntPtr]::Zero
try {
    $passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
    $plainPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
    $env:ZG_GATEWAY_SECRET = $gatewaySecret
    $env:ZG_ADMIN_PASSWORD = $plainPassword
    $env:ZG_ADMIN_USERNAME = 'admin'
    $env:ZG_API_BASE_URL = $BaseUrl
    $env:ZG_APP_ORIGIN = $Origin
    & python scripts\upload-source-query-seed.py
    if ($LASTEXITCODE -ne 0) {
        throw "知识上传脚本失败，退出码：$LASTEXITCODE"
    }
}
finally {
    if ($passwordPointer -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer)
    }
    Remove-Item Env:ZG_GATEWAY_SECRET -ErrorAction SilentlyContinue
    Remove-Item Env:ZG_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:ZG_ADMIN_USERNAME -ErrorAction SilentlyContinue
    Remove-Item Env:ZG_API_BASE_URL -ErrorAction SilentlyContinue
    Remove-Item Env:ZG_APP_ORIGIN -ErrorAction SilentlyContinue
}
