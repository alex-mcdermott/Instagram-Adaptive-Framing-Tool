@echo off
setlocal
title Remove Right-Click Menu - Instagram Adaptive Framing Tool
cd /d "%~dp0"

if exist "Add White Frame.exe" (
    "Add White Frame.exe" --uninstall-context-menu
) else if exist "Add Black Frame.exe" (
    "Add Black Frame.exe" --uninstall-context-menu
) else (
    echo Could not find "Add White Frame.exe" in this folder.
    pause
    exit /b 1
)
