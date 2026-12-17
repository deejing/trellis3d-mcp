<#
.SYNOPSIS
Runs trellis3d tools inside the WSL distribution of this installation.

.DESCRIPTION
Commands:
  generate [image ...] [options]   Image(s) -> model folders in .\output (default: new images in .\input)
  web                              Microsoft's TRELLIS.2 web interface on http://localhost:7860
  test [resolution]                Runs every MCP tool once (trellis3d/testclient.py)
  shell                            Opens a shell in the Ubuntu distribution

.EXAMPLE
.\generate.bat
.\generate.bat C:\pictures\lantern.png --resolution 512 --faces 60000 --voxel-resolution 64
powershell -File windows\run.ps1 web
#>

. "$PSScriptRoot\common.ps1"

$config = Read-Config
if (-not $config) {
    Stop-WithError 'Not installed yet: please run install.bat first.'
}
$distro = $config.distro
$repoWsl = ConvertTo-WslPath $RepoRoot

$command = if ($args.Count -gt 0) { $args[0] } else { 'generate' }
$rest = @($args | Select-Object -Skip 1)

switch ($command) {
    'generate' {
        # Image files (also dragged onto generate.bat) become WSL paths; options pass through unchanged.
        # The arguments travel as JSON in an environment variable (WSLENV), never through the bash command
        # line, so a file name with quotes or semicolons cannot run commands.
        $arguments = @(foreach ($argument in $rest) {
            if (Test-Path -LiteralPath $argument) {
                ConvertTo-WslPath (Resolve-Path -LiteralPath $argument).Path
            } else {
                [string]$argument
            }
        })
        $env:TRELLIS3D_ARGV = ConvertTo-Json -InputObject $arguments -Compress
        $env:WSLENV = if ($env:WSLENV) { "$env:WSLENV`:TRELLIS3D_ARGV" } else { 'TRELLIS3D_ARGV' }
        & wsl.exe --distribution $distro '--' bash -lc "$CondaActivate && cd '$repoWsl' && python -m trellis3d.cli"
    }
    'web' {
        Write-Info 'Starting the web interface; the browser opens in about 90 seconds. Stop with Ctrl+C.'
        Start-Job { Start-Sleep -Seconds 90; Start-Process 'http://localhost:7860' } | Out-Null
        & wsl.exe --distribution $distro '--' bash -lc "$CondaActivate && cd ~/TRELLIS.2 && python app.py"
    }
    'test' {
        $resolution = if ($rest.Count -gt 0) { $rest[0] } else { '512' }
        if ($resolution -notin '512', '1024', '1024_cascade', '1536_cascade') {
            Stop-WithError "Unknown resolution '$resolution'. Use 512, 1024, 1024_cascade or 1536_cascade."
        }
        & wsl.exe --distribution $distro '--' bash -lc "$CondaActivate && cd '$repoWsl' && python trellis3d/testclient.py $resolution"
    }
    'shell' {
        & wsl.exe --distribution $distro
    }
    default {
        Stop-WithError "Unknown command '$command'. Use: generate, web, test or shell."
    }
}
