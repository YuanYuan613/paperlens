<#
.SYNOPSIS
    PaperLens Local Studio — Windows PowerShell 1-Click Launcher.
.DESCRIPTION
    Starts PaperLens Local Studio in your default browser with zero CLI commands.
    Automatically detects local source tree or installs `paperlens[pdf]` from PyPI if missing.
.PARAMETER Db
    Optional path to an existing or new SQLite database (.sqlite).
.PARAMETER Port
    Localhost port (default: 8765).
.PARAMETER Lang
    Default interface language: "zh" or "en" (default: "zh").
#>
param(
    [string]$Db = "",
    [int]$Port = 8765,
    [ValidateSet("zh", "en")]
    [string]$Lang = "zh"
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  PaperLens Local Studio - 100% Local Academic Engine" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# Find Python 3.10+
$pyExe = $null
$pyPrefix = @()
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $pyExe = "py"
        $pyPrefix = @("-3")
    }
}
if (-not $pyExe -and (Get-Command python -ErrorAction SilentlyContinue)) {
    & python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $pyExe = "python"
        $pyPrefix = @()
    }
}
if (-not $pyExe) {
    Write-Host "[ERROR] Python 3.10+ was not found on PATH." -ForegroundColor Red
    Write-Host "Download from https://www.python.org/downloads/ and check 'Add Python to PATH'." -ForegroundColor Yellow
    Read-Host "Press Enter to close"
    exit 1
}

$repoSrc = Join-Path $PSScriptRoot "..\src"
if (Test-Path (Join-Path $repoSrc "paperlens\cli.py")) {
    $env:PYTHONPATH = (Resolve-Path $repoSrc).Path
} else {
    & $pyExe @($pyPrefix + @("-c", "import paperlens")) 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[INFO] Installing paperlens[pdf] from PyPI..." -ForegroundColor Yellow
        & $pyExe @($pyPrefix + @("-m", "pip", "install", "-U", "paperlens[pdf]"))
        if ($LASTEXITCODE -ne 0) {
            & $pyExe @($pyPrefix + @("-m", "pip", "install", "-U", "paperlens"))
        }
    }
}

if (-not $Db) {
    $sampleDb = Join-Path $PSScriptRoot "..\data\sample_db.sqlite"
    if (Test-Path $sampleDb) {
        $Db = (Resolve-Path $sampleDb).Path
    } else {
        $defaultDir = Join-Path $env:USERPROFILE "PaperLens"
        New-Item -ItemType Directory -Force -Path $defaultDir | Out-Null
        $Db = Join-Path $defaultDir "my_library.sqlite"
    }
}

Write-Host "[DB]   $Db" -ForegroundColor Green
Write-Host "[URL]  http://127.0.0.1:$Port/" -ForegroundColor Green
Write-Host "[TIP]  Keep this window open while using PaperLens Studio. Press Ctrl+C to stop." -ForegroundColor DarkGray
Write-Host ""

& $pyExe @($pyPrefix + @("-m", "paperlens.cli", "serve", "--db", $Db, "--port", "$Port", "--lang", $Lang))
