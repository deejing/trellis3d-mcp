<#
.SYNOPSIS
Removes trellis3d: the MCP registration with Claude Code and the WSL distribution (Ubuntu, CUDA, models).

.DESCRIPTION
The results in .\output stay unless you choose to delete them as well. The repository folder itself is left
in place; delete it afterwards if you like.
#>

. "$PSScriptRoot\common.ps1"

$config = Read-Config
$distro = if ($config) { $config.distro } else { 'trellis3d' }

Write-Host "This removes the MCP server '$McpName' from Claude Code and the WSL distribution '$distro'"
Write-Host '(Ubuntu, CUDA, Python environment and models, about 40 GB). This cannot be undone.'
if ((Read-Host 'Remove it? [y/N]') -notmatch '^[yY]') {
    Write-Host 'Cancelled.'
    exit 0
}

if (Get-Command claude -ErrorAction SilentlyContinue) {
    & claude mcp remove $McpName --scope user
}
if ((Get-WslDistributions) -contains $distro) {
    & wsl.exe --unregister $distro
}
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $RepoRoot 'wsl'), $ConfigPath

$output = Join-Path $RepoRoot 'output'
if ((Read-Host "Also delete the results in $output? [y/N]") -match '^[yY]') {
    Remove-Item -Recurse -Force $output
}
Write-Host 'Removed. You can delete the repository folder now.' -ForegroundColor Green
