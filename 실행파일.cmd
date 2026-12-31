@echo off
setlocal
set "FIRSTCHULGEUN_LAUNCHER=%~f0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$parts = [regex]::Split([IO.File]::ReadAllText($env:FIRSTCHULGEUN_LAUNCHER), '(?m)^:powershell\r?$', 2); & ([scriptblock]::Create($parts[1]))"
if errorlevel 1 (
    pause
    exit /b 1
)
exit /b 0

:powershell
$ErrorActionPreference = 'Stop'
try {
    $main = [IO.Path]::GetDirectoryName($env:FIRSTCHULGEUN_LAUNCHER)
    if (-not (Test-Path -LiteralPath (Join-Path $main 'dev.ps1') -PathType Leaf)) {
        $main = Join-Path $main 'main'
    }
    Set-Location -LiteralPath $main
    & (Join-Path $main 'dev.ps1') start

    $env:ACADEMY_CONFIG = Join-Path $main 'config.toml'
    if (-not (Test-Path -LiteralPath $env:ACADEMY_CONFIG)) {
        $env:ACADEMY_CONFIG = Join-Path $main 'config.example.toml'
    }

    $python = Join-Path $main '.venv\Scripts\python.exe'
    $login = & $python -I -B -c "import sys; sys.path.insert(0, '.'); from app.config import Config, LOOPBACK; print('http://{}:{}/login'.format(LOOPBACK, Config('main').port))"
    if ($LASTEXITCODE -ne 0 -or -not $login) {
        throw '로그인 주소를 읽지 못했습니다.'
    }

    $request = [Net.HttpWebRequest]::Create($login)
    $request.Proxy = $null
    $request.AllowAutoRedirect = $false
    $request.Timeout = 5000
    $response = $request.GetResponse()
    try {
        if ([int]$response.StatusCode -ne 200) {
            throw "로그인 화면 응답이 올바르지 않습니다 ($($response.StatusCode))."
        }
    } finally {
        $response.Close()
    }
    Start-Process -FilePath $login
    Write-Host "로그인 화면을 열었습니다. $login"
} catch {
    Write-Host "첫출근을 열지 못했습니다. $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
