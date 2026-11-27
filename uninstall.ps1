#!/usr/bin/env pwsh
# Antigravity UI uninstaller (Windows)
# Removes the installed Google Antigravity plugin bundle (%USERPROFILE%\.gemini\config\plugins\antigravity-ui).

$ErrorActionPreference = "Stop"

function Write-Color($Color, $Text) {
    Write-Host $Text -ForegroundColor $Color
}

function Main {
    $PluginDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\antigravity-ui"

    Write-Color Cyan "=== Uninstalling antigravity-ui ==="
    Write-Host ""

    if (-not (Test-Path $PluginDir -PathType Container)) {
        Write-Color Yellow "Nothing to remove. Antigravity UI is not installed at $PluginDir."
        return
    }

    Remove-Item -Recurse -Force $PluginDir
    Write-Color Green "  Removed: $PluginDir"
    Write-Host ""
    Write-Color Cyan "=== antigravity-ui uninstalled ==="
}

Main
