@echo off
rem Double-click: turns every new image in "input" into a model folder in "output".
rem Or drag images onto this file. Options, e.g.: generate.bat --resolution 512 --faces 60000 --voxel-resolution 64
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0windows\run.ps1" generate %*
pause
