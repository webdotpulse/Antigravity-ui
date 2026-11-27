# Antigravity UI Installer for Windows (Google Antigravity Plugin)
# Pure ASCII PowerShell installation script for PowerShell 5.1 and pwsh.

$ErrorActionPreference = "Stop"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "|   Antigravity UI - Installer             |" -ForegroundColor Cyan
Write-Host "|   Google Antigravity Native Plugin       |" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

$MinMinor = 11
$MaxMinor = 14
$script:SeenPython = @()

function Invoke-External {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [Parameter(Mandatory = $true)][string[]]$Args,
        [switch]$Quiet
    )

    $previousErrorActionPreference = $ErrorActionPreference
    $hasNativePreference = $null -ne (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue)
    if ($hasNativePreference) {
        $previousNativePreference = $PSNativeCommandUseErrorActionPreference
    }

    try {
        $ErrorActionPreference = 'Continue'
        if ($hasNativePreference) {
            $PSNativeCommandUseErrorActionPreference = $false
        }

        $output = & $Exe @Args 2>&1 | ForEach-Object { $_.ToString() }
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        if ($hasNativePreference) {
            $PSNativeCommandUseErrorActionPreference = $previousNativePreference
        }
    }

    if (-not $Quiet -and $null -ne $output -and $output.Count -gt 0) {
        $output | ForEach-Object { Write-Host $_ }
    }

    return @{ ExitCode = $exitCode; Output = $output }
}

function Test-PythonCandidate {
    param(
        [Parameter(Mandatory = $true)][string]$Exe,
        [string[]]$Args = @()
    )

    $pythonCmd = Get-Command -Name $Exe -ErrorAction SilentlyContinue
    if ($null -eq $pythonCmd) {
        return $null
    }

    $probeCode = "import sys; print(sys.executable); print(sys.version.split()[0]); raise SystemExit(0 if (3, $MinMinor) <= sys.version_info[:2] <= (3, $MaxMinor) else 1)"
    $probe = Invoke-External -Exe $Exe -Args @($Args + @('-c', $probeCode)) -Quiet
    $probeText = ($probe.Output -join "`n")

    if ($probeText -match 'Microsoft Store|WindowsApps|App execution alias|was not found') {
        return $null
    }

    if ($probe.ExitCode -ne 0) {
        if ($probe.ExitCode -eq 1 -and $probe.Output.Count -ge 2 -and "$($probe.Output[1])" -match '^\d+\.\d+') {
            $script:SeenPython += "$($probe.Output[1]) ($(@($Exe) + $Args -join ' '))"
        }
        return $null
    }

    return @{ Exe = $Exe; Args = $Args }
}

function Resolve-Python {
    if ($env:AGY_UI_PYTHON) {
        return Test-PythonCandidate -Exe $env:AGY_UI_PYTHON -Args @()
    }

    $candidates = @(
        @{ Exe = 'py'; Args = @('-3') },
        @{ Exe = 'python3'; Args = @() },
        @{ Exe = 'python'; Args = @() }
    )
    for ($minor = $MaxMinor; $minor -ge $MinMinor; $minor--) {
        $candidates += @{ Exe = 'py'; Args = @("-3.$minor") }
        $candidates += @{ Exe = "python3.$minor"; Args = @() }
    }

    foreach ($candidate in $candidates) {
        $resolved = Test-PythonCandidate -Exe $candidate.Exe -Args $candidate.Args
        if ($null -ne $resolved) {
            return $resolved
        }
    }

    return $null
}

$python = Resolve-Python
if ($null -eq $python) {
    $found = 'no Python'
    if ($script:SeenPython.Count -gt 0) { $found = $script:SeenPython -join ', ' }
    Write-Host "[x] Antigravity UI needs Python 3.$MinMinor to 3.$MaxMinor. Found: $found." -ForegroundColor Red
    exit 1
}

$PluginDir = Join-Path $env:USERPROFILE ".gemini\config\plugins\antigravity-ui"
$RepoUrl = "https://github.com/webdotpulse/Antigravity-ui"
$RepoTag = if ($env:AGY_UI_TAG) { $env:AGY_UI_TAG } else { 'v1.0.0' }

$LocalRoot = $null
if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'plugin.json')) -and (Test-Path (Join-Path $PSScriptRoot 'skills\ui')) -and (-not $env:AGY_UI_TAG)) {
    $LocalRoot = $PSScriptRoot
}

$TempDir = Join-Path $env:TEMP "antigravity-ui-install"
$keepTemp = ($env:AGY_UI_KEEP_TEMP -eq '1')

try {
    if ($null -ne $LocalRoot) {
        $SourceRoot = $LocalRoot
        Write-Host "=> Installing from local checkout: $SourceRoot" -ForegroundColor Yellow
    } else {
        git --version | Out-Null
        if (Test-Path $TempDir) {
            Remove-Item -Recurse -Force $TempDir
        }
        Write-Host ">> Downloading Antigravity UI ($RepoTag)..." -ForegroundColor Yellow
        $clone = Invoke-External -Exe 'git' -Args @('clone','--depth','1','--branch',$RepoTag,$RepoUrl,$TempDir) -Quiet
        if ($clone.ExitCode -ne 0) {
            throw "git clone failed. Output:`n$($clone.Output -join "`n")"
        }
        $SourceRoot = $TempDir
    }

    New-Item -ItemType Directory -Force -Path $PluginDir | Out-Null

    Write-Host "=> Installing plugin manifests, rules, skills, hooks, and subagents..." -ForegroundColor Yellow
    foreach ($fileName in @('plugin.json', 'hooks.json', 'ui.yaml.example', 'README.md', 'LICENSE')) {
        $srcFile = Join-Path $SourceRoot $fileName
        if (Test-Path $srcFile) {
            Copy-Item -Force $srcFile (Join-Path $PluginDir $fileName)
        }
    }

    foreach ($subdir in @('assets', 'rules', 'skills', 'agents', 'scripts', 'hooks')) {
        $srcSub = Join-Path $SourceRoot $subdir
        if (Test-Path $srcSub) {
            $dstSub = Join-Path $PluginDir $subdir
            if (Test-Path $dstSub) {
                Remove-Item -Recurse -Force $dstSub
            }
            New-Item -ItemType Directory -Force -Path $dstSub | Out-Null
            Copy-Item -Recurse -Force (Join-Path $srcSub '*') $dstSub
        }
    }

    Write-Host "=> Verifying zero-dependency Python runtime..." -ForegroundColor Yellow
    $runtimeScript = Join-Path $PluginDir 'scripts\runtime.py'
    $runtime = Invoke-External -Exe $python.Exe -Args @($python.Args + @($runtimeScript, 'doctor'))
    if ($runtime.ExitCode -ne 0) {
        throw "Runtime verification failed. Installation is incomplete."
    }
} catch {
    Write-Host ""
    Write-Host "[x] Installation failed: $($_.Exception.Message)" -ForegroundColor Red
    throw
} finally {
    if (-not $keepTemp -and (Test-Path $TempDir)) {
        Remove-Item -Recurse -Force $TempDir
    }
}

Write-Host ""
Write-Host "[+] Antigravity UI installed successfully!" -ForegroundColor Green
Write-Host "    Plugin path: $PluginDir" -ForegroundColor Gray
Write-Host "    Manage in Antigravity: customization://antigravity-ui" -ForegroundColor Cyan
