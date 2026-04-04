$ErrorActionPreference = "Stop"

$helpers = Join-Path $PSScriptRoot "runtime_helpers.ps1"
. $helpers

$root = Split-Path -Parent $PSScriptRoot
$python = Get-AgentPython -RepoRoot $root
$formalStack = Join-Path $PSScriptRoot "formal_stack.py"

$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"

function Open-FrontendUrl {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Url
    )

    try {
        Start-Process $Url | Out-Null
        return $true
    } catch {
    }

    try {
        Start-Process -FilePath "explorer.exe" -ArgumentList $Url | Out-Null
        return $true
    } catch {
    }

    try {
        Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "start", "", $Url | Out-Null
        return $true
    } catch {
    }

    return $false
}

& $python $formalStack start
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) {
    exit $exitCode
}

$frontendUrl = "http://127.0.0.1:3000/"
if (-not (Open-FrontendUrl -Url $frontendUrl)) {
    Write-Warning "Skylar started, but the browser could not be opened automatically. Open $frontendUrl manually."
}

exit 0
