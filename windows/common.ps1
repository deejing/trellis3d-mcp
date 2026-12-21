# Shared helpers for install.ps1, run.ps1 and uninstall.ps1. Dot-source it: . "$PSScriptRoot\common.ps1"
# Keep this file ASCII-only: Windows PowerShell 5.1 reads scripts without a BOM as ANSI.

$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'   # makes wsl.exe print UTF-8 instead of UTF-16

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$ConfigPath = Join-Path $RepoRoot 'config.json'
$McpName = 'trellis3d'
$CondaActivate = 'source ~/miniforge3/etc/profile.d/conda.sh && conda activate trellis2'

# ---------------------------------------------------------------- output

function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "==> $Text" -ForegroundColor Cyan
}

function Write-Info([string]$Text) {
    Write-Host "    $Text"
}

function Write-Caution([string]$Text) {
    Write-Host "    ! $Text" -ForegroundColor Yellow
}

function Stop-WithError([string]$Text) {
    Write-Host ''
    Write-Host "ERROR: $Text" -ForegroundColor Red
    exit 1
}

function Confirm-Choice([string]$Question, [switch]$AssumeYes) {
    if ($AssumeYes) { return $true }
    $answer = Read-Host "    $Question [Y/n]"
    return ($answer -eq '' -or $answer -match '^[yY]')
}

# ---------------------------------------------------------------- WSL

function ConvertTo-WslPath([string]$Path) {
    # Converted here on purpose: wsl.exe drops backslashes from arguments ("F:\x" arrives as "F:x").
    $full = [System.IO.Path]::GetFullPath($Path)
    if ($full -notmatch '^([A-Za-z]):\\(.*)$') {
        throw "Unsupported path: $full"
    }
    return '/mnt/' + $Matches[1].ToLower() + '/' + ($Matches[2] -replace '\\', '/')
}

function Get-WslDistributions {
    return (& wsl.exe --list --quiet) -split "`r?`n" |
        ForEach-Object { $_.Trim() } |
        Where-Object { $_ }
}

function Invoke-Wsl {
    <#
    .SYNOPSIS
    Runs a bash command in the distribution, shows its output live and returns the exit code.
    #>
    param(
        [Parameter(Mandatory)] [string]$Distro,
        [Parameter(Mandatory)] [string]$Command,
        [switch]$AsRoot
    )
    $userArgs = if ($AsRoot) { @('--user', 'root') } else { @() }
    # Out-Host keeps the output on screen instead of in this function's return value.
    & wsl.exe --distribution $Distro @userArgs '--' bash -lc $Command | Out-Host
    return $LASTEXITCODE
}

# ---------------------------------------------------------------- config.json

function Read-Config {
    if (-not (Test-Path $ConfigPath)) { return $null }
    return Get-Content $ConfigPath -Raw | ConvertFrom-Json
}

function Save-Config([hashtable]$Values) {
    # Keeps keys the user added by hand (output_dir, candy_bake, ...).
    $config = @{}
    $existing = Read-Config
    if ($existing) {
        foreach ($property in $existing.PSObject.Properties) { $config[$property.Name] = $property.Value }
    }
    foreach ($key in $Values.Keys) { $config[$key] = $Values[$key] }
    $config | ConvertTo-Json | Set-Content -Path $ConfigPath -Encoding ASCII
}
