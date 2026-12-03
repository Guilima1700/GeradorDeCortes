param([switch]$PrepararModelos, [int]$Porta = 8765)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$studioPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $studioPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& $studioPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($PrepararModelos) {
    & $studioPython -m studio prepare
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Confira quais modelos estao indisponiveis. O editor manual ainda pode ser iniciado.' }
}
$studioLockHash = (Get-FileHash -LiteralPath 'package-lock.json').Hash
$studioStamp = 'node_modules\.recorte-lock'
$studioDependenciesReady = (Test-Path -LiteralPath $studioStamp) -and
    ((Get-Content -LiteralPath $studioStamp -Raw).Trim() -eq $studioLockHash) -and
    (Test-Path -LiteralPath 'node_modules\.bin\vite.cmd') -and
    (Test-Path -LiteralPath 'node_modules\.bin\tsc.cmd') -and
    (Test-Path -LiteralPath 'node_modules\ffprobe-static\bin\win32\x64\ffprobe.exe')
if (-not $studioDependenciesReady) {
    Write-Host 'Instalando dependencias da interface. Aguarde a conclusao do npm.'
    npm.cmd ci
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Set-Content -LiteralPath $studioStamp -Value $studioLockHash -Encoding ASCII
}
npm.cmd run build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$studioUrl = "http://127.0.0.1:$Porta"
try {
    $studioStatus = Invoke-RestMethod -Uri "$studioUrl/api/status" -TimeoutSec 2
} catch {
    $studioStatus = $null
}
if ($studioStatus -and $studioStatus.worker -and $studioStatus.ffmpeg -and $studioStatus.whisper) {
    if (-not $studioStatus.youtube_import) {
        Write-Error 'Uma versao anterior do Recorte Studio esta em execucao. Encerre a instancia anterior e execute este script novamente.'
    }
    Write-Host "Recorte Studio ja esta em execucao em $studioUrl"
    Start-Process $studioUrl
    exit 0
}
& $studioPython -m studio serve --open --port $Porta
exit $LASTEXITCODE

