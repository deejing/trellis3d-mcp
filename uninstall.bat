@echo off
rem Removes the MCP registration and the WSL distribution of trellis3d.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\uninstall.ps1"
pause
