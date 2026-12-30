param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('init','virtual-accounts','start','stop','smoke')]
    [string]$Action
)

$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$runtime = Join-Path $PSScriptRoot '.runtime'
$config = Join-Path $PSScriptRoot 'config.toml'
if (-not (Test-Path -LiteralPath $config)) {
    $config = Join-Path $PSScriptRoot 'config.example.toml'
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw '먼저 README의 Python 설치 명령을 실행하세요.'
}
foreach ($name in 'initdb', 'pg_ctl', 'postgres') {
    if (-not (Test-Path -LiteralPath "$runtime\pgsql\bin\$name.exe" -PathType Leaf)) {
        throw 'README에 나온 PostgreSQL 바이너리 경로를 확인하세요.'
    }
}

function Assert-Port($Connections, [int]$Port, [string]$PidFile) {
    $listeners = @($Connections | Where-Object LocalPort -eq $Port)
    if (-not $listeners) { return }
    $expected = if (Test-Path -LiteralPath $PidFile -PathType Leaf) {
        Get-Content -LiteralPath $PidFile -TotalCount 1
    }
    if (-not $expected -or ($listeners | Where-Object { $_.OwningProcess -ne $expected })) {
        throw "$Port 포트가 다른 프로세스에서 사용 중입니다. 이 폴더의 설정을 확인하세요."
    }
}

$environment = @{
    ACADEMY_RUNTIME = $runtime
    ACADEMY_CONFIG = $config
    PYTHONPATH = $PSScriptRoot
    PYTHONHOME = $null
    PYTHONNOUSERSITE = '1'
    PYTHONUTF8 = '1'
    PYTHONDONTWRITEBYTECODE = '1'
    PGPASSFILE = "$runtime\main\no-pgpass"
    PGSERVICEFILE = "$runtime\main\no-pgservice"
}
foreach ($name in 'PGHOST','PGHOSTADDR','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGSERVICE','PGOPTIONS') {
    $environment[$name] = $null
}

$previous = @{}
Push-Location -LiteralPath $PSScriptRoot
try {
    foreach ($entry in $environment.GetEnumerator()) {
        $previous[$entry.Key] = [Environment]::GetEnvironmentVariable($entry.Key, 'Process')
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, 'Process')
    }
    $ports = & $python -c "from app.config import Config; c = Config('main'); print(c.port); print(c.db_port)"
    if ($LASTEXITCODE -or $ports.Count -ne 2) { throw 'config.toml을 읽지 못했습니다.' }
    $appPort, $dbPort = [int]$ports[0], [int]$ports[1]
    $reserved = @(8790,8791,8792,8794,8795,8796,55471,55472,55473,55475,55476,55477)
    if ($appPort -eq $dbPort -or ($reserved -contains $appPort) -or ($reserved -contains $dbPort) -or
        $appPort -lt 1024 -or $appPort -gt 65535 -or $dbPort -lt 1024 -or $dbPort -gt 65535) {
        throw '원본과 겹치지 않는 1024~65535 사이의 서로 다른 두 포트를 지정하세요.'
    }
    $dbConf = "$runtime\main\data\postgresql.conf"
    if (Test-Path -LiteralPath $dbConf -PathType Leaf) {
        $savedPort = Select-String -LiteralPath $dbConf -Pattern '^\s*port\s*=\s*(\d+)' | Select-Object -Last 1
        if (-not $savedPort -or [int]$savedPort.Matches[0].Groups[1].Value -ne $dbPort) {
            throw '초기화한 DB의 포트와 config.toml의 db_port가 다릅니다. 초기화 때 정한 포트를 복원하세요.'
        }
    }
    $listeners = Get-NetTCPConnection -State Listen -ErrorAction Stop
    Assert-Port $listeners $appPort "$runtime\main\app.pid"
    Assert-Port $listeners $dbPort "$runtime\main\data\postmaster.pid"
    switch ($Action) {
        'init' { & $python -m app.manage init main }
        'virtual-accounts' { & $python -m app.manage virtual-accounts main }
        'start' { & $python -m app.control on main --quiet }
        'stop' { & $python -m app.control off main --quiet }
        'smoke' {
            if (-not ($listeners | Where-Object LocalPort -eq $appPort)) { throw '개발 서버를 먼저 켜세요.' }
            & $python -m tests.smoke
        }
    }
    if ($LASTEXITCODE) { throw "$Action 작업이 실패했습니다. 종료 코드 $LASTEXITCODE" }
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
    Pop-Location
}
