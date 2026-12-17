@echo off
rem Installs trellis3d (Windows, NVIDIA GPU, WSL2). Safe to run again.
rem Options: -Distro <name>  -NoMcp  -Yes   (see: Get-Help .\windows\install.ps1 -Detailed)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\install.ps1" %*
pause
