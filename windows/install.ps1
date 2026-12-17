<#
.SYNOPSIS
Installs trellis3d on Windows: Ubuntu in WSL2, CUDA, Microsoft's TRELLIS.2, the models and the MCP server.

.DESCRIPTION
Everything is placed inside the repository folder (the Ubuntu disk goes to .\wsl). Safe to run again:
finished steps are skipped, so simply start it once more after fixing a problem or once Hugging Face
has granted access to a gated model.

.PARAMETER Distro
Name of the WSL distribution to create. Default: trellis3d

.PARAMETER NoMcp
Do not register the MCP server with Claude Code.

.PARAMETER Yes
Answer every question with yes.

.EXAMPLE
.\install.bat
.\install.bat -Distro trellis3d-test -NoMcp
#>
[CmdletBinding()]
param(
    [string]$Distro = 'trellis3d',
    [switch]$NoMcp,
    [switch]$Yes
)

. "$PSScriptRoot\common.ps1"

$MinVramMb = 7500
$LowVramMb = 12000
$MinDriver = 570
$MinFreeGb = 45
$GatedModels = @(
    'https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m',
    'https://huggingface.co/briaai/RMBG-2.0'
)

# ---------------------------------------------------------------- steps

function Test-Requirements {
    Write-Step '1/7 Checking the system'

    if ($RepoRoot -match '[^\x21-\x7E]') {
        Stop-WithError "The folder path must not contain spaces or special characters: $RepoRoot`n       Move the folder to a path like C:\trellis3d and start again."
    }

    if (-not (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue)) {
        Stop-WithError 'No NVIDIA GPU or driver found. On Windows, TRELLIS.2 needs an NVIDIA card (RTX 30/40/50).'
    }
    $gpuLine = & nvidia-smi.exe --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits | Select-Object -First 1
    $name, $vramMb, $driver = $gpuLine.Split(',') | ForEach-Object { $_.Trim() }
    Write-Info "GPU: $name, $([math]::Round([int]$vramMb / 1024)) GB, driver $driver"
    if ([int]$vramMb -lt $MinVramMb) { Stop-WithError 'At least 8 GB of video memory are required.' }
    if ([int]$vramMb -lt $LowVramMb) { Write-Caution 'Less than 12 GB of video memory: use resolution 512.' }
    if ([double]$driver -lt $MinDriver) { Write-Caution "Driver older than $MinDriver - please update it if something fails later." }

    & wsl.exe --status *> $null
    if ($LASTEXITCODE -ne 0) {
        Stop-WithError ("WSL2 is not set up. Run this in a PowerShell as administrator:`n" +
                        "           wsl --install --no-distribution`n" +
                        "       then restart Windows and start install.bat again.")
    }

    $drive = (Get-Item $RepoRoot).PSDrive
    $freeGb = [math]::Round($drive.Free / 1GB)
    Write-Info "Free space on drive $($drive.Name): $freeGb GB"
    $alreadyInstalled = Test-Path (Join-Path $RepoRoot 'wsl\ext4.vhdx')
    if (-not $alreadyInstalled -and $freeGb -lt $MinFreeGb) {
        Stop-WithError "At least $MinFreeGb GB of free space are required (Ubuntu, CUDA, models)."
    }
}

function Install-Distribution {
    $location = Join-Path $RepoRoot 'wsl'
    Write-Step "2/7 Ubuntu 22.04 as WSL distribution '$Distro' in $location"

    if ((Get-WslDistributions) -contains $Distro) {
        Write-Info 'already installed'
        return
    }
    New-Item -ItemType Directory -Force -Path $location | Out-Null
    & wsl.exe --install Ubuntu-22.04 --name $Distro --location $location --no-launch
    if ($LASTEXITCODE -ne 0) {
        Stop-WithError 'Ubuntu could not be installed. Often "wsl --update" helps; then start install.bat again.'
    }
}

function Install-CudaToolkit([string]$RepoWsl) {
    Write-Step '3/7 Build tools and CUDA 12.4 (about 4 GB, a few minutes)'
    $exitCode = Invoke-Wsl -Distro $Distro -AsRoot -Command "bash '$RepoWsl/linux/setup-root.sh' trellis"
    if ($exitCode -ne 0) { Stop-WithError 'Setup as root failed (see above).' }
    & wsl.exe --terminate $Distro | Out-Null   # restart so the new default user takes effect
}

function Install-Trellis([string]$RepoWsl) {
    Write-Step '4/7 TRELLIS.2 and the Python environment (first time: 30-90 minutes of compiling)'
    $exitCode = Invoke-Wsl -Distro $Distro -Command "bash '$RepoWsl/linux/setup-user.sh'"
    if ($exitCode -ne 0) { Stop-WithError 'Setting up TRELLIS.2 failed (see above). You can start install.bat again.' }
}

function Connect-HuggingFace([string]$RepoWsl) {
    <#
    .OUTPUTS
    0 = ready, 2 = access to a gated model still pending.
    #>
    Write-Step '5/7 Hugging Face (free account; two models need approval)'
    $check = "$CondaActivate && cd '$RepoWsl' && python -m trellis3d.check_access cuda"

    $state = Invoke-Wsl -Distro $Distro -Command $check
    if ($state -eq 0) { return 0 }

    Write-Info 'In your browser (create an account or log in):'
    Write-Info "  1. $($GatedModels[0])  -> request access"
    Write-Info "  2. $($GatedModels[1])  -> accept the conditions"
    if (Confirm-Choice 'Open both pages in your browser now?' -AssumeYes:$Yes) {
        $GatedModels | ForEach-Object { Start-Process $_ }
    }

    if ($state -eq 1) {
        Write-Info 'Now log in: choose "Log in with your browser" (or paste a read token).'
        # Start-Process keeps the login menu interactive and its output out of this function's return value.
        $login = "--distribution $Distro -- bash -lc `"$CondaActivate && hf auth login`""
        Start-Process -FilePath wsl.exe -ArgumentList $login -NoNewWindow -Wait
    } else {
        Read-Host '    Access requested? Press Enter to check again' | Out-Null
    }

    $state = Invoke-Wsl -Distro $Distro -Command $check
    if ($state -eq 1) { Stop-WithError 'Not logged in to Hugging Face. Start install.bat again.' }
    if ($state -eq 2) { Write-Caution 'Access is still pending (Meta approves DINOv3 by hand). Start install.bat again once granted.' }
    return $state
}

function Get-Models([string]$RepoWsl) {
    Write-Step '6/7 Downloading the models (about 17 GB)'
    Invoke-Wsl -Distro $Distro -Command "bash '$RepoWsl/linux/download-models.sh'" | Out-Null

    Save-Config @{ backend = 'cuda'; distro = $Distro }
    foreach ($folder in 'input', 'output') {
        New-Item -ItemType Directory -Force -Path (Join-Path $RepoRoot $folder) | Out-Null
    }
}

function Register-McpServer([string]$RepoWsl) {
    Write-Step "7/7 Registering the MCP server '$McpName' with Claude Code"
    $serverCommand = "$CondaActivate && exec python '$RepoWsl/trellis3d/server.py'"

    if ($NoMcp) {
        Write-Info 'skipped (-NoMcp)'
        return
    }
    if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
        Write-Caution 'Claude Code ("claude" command) not found. See README, section "Registering by hand".'
        Write-Info "Command: wsl.exe -d $Distro -- bash -lc `"$serverCommand`""
        return
    }
    if (-not (Confirm-Choice "Register MCP server '$McpName' for all your projects?" -AssumeYes:$Yes)) {
        return
    }

    & claude mcp remove $McpName --scope user *> $null
    & claude mcp add --scope user $McpName '--' wsl.exe -d $Distro '--' bash -lc $serverCommand
    if ($LASTEXITCODE -eq 0) {
        Write-Info 'registered - available in new Claude sessions'
    } else {
        Write-Caution 'Registering failed, see README.'
    }
}

function Write-Summary([int]$AccessState) {
    Write-Host ''
    if ($AccessState -eq 2) {
        Write-Host 'Almost done: a Hugging Face approval is still missing. Start install.bat again once granted.' -ForegroundColor Yellow
        return
    }
    Write-Host 'Done!' -ForegroundColor Green
    Write-Host '  - In Claude: drop an image into the chat and write "Turn this into a 3D model".'
    Write-Host '  - Without Claude: put images into "input" and start generate.bat.'
    Write-Host "  - Results: $RepoRoot\output"
}

# ---------------------------------------------------------------- main

Write-Host 'trellis3d - local image-to-3D with TRELLIS.2' -ForegroundColor Green
Write-Host "Folder: $RepoRoot"

Test-Requirements
Install-Distribution
$repoWsl = ConvertTo-WslPath $RepoRoot
Write-Info "Repository inside Ubuntu: $repoWsl"
Install-CudaToolkit $repoWsl
Install-Trellis $repoWsl
$accessState = Connect-HuggingFace $repoWsl
Get-Models $repoWsl
Register-McpServer $repoWsl
Write-Summary $accessState
