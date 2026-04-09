$ErrorActionPreference = "Stop"

function Get-AgentRepoRoot {
    param(
        [string]$BasePath = $PSScriptRoot
    )

    return (Split-Path -Parent $BasePath)
}

function Get-AgentPython {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepoRoot
    )

    if ($env:PYTHON_BIN) {
        return $env:PYTHON_BIN
    }

    $candidates = @(
        (Get-CondaPython),
        (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
        (Join-Path $RepoRoot ".venv\bin\python")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }

    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCommand) {
        return $pythonCommand.Source
    }

    throw "Unable to find a Python interpreter. Set PYTHON_BIN or create .venv."
}

function Get-CondaPython {
    if (-not $env:CONDA_PREFIX) {
        return $null
    }

    $candidates = @(
        (Join-Path $env:CONDA_PREFIX "python.exe"),
        (Join-Path $env:CONDA_PREFIX "bin\python")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }

    return $null
}

function Assert-AgentPythonModule {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Python,
        [Parameter(Mandatory = $true)]
        [string]$ModuleName
    )

    $null = & $Python -c "import $ModuleName" 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw "Python interpreter '$Python' cannot import '$ModuleName'. Activate the correct environment or set PYTHON_BIN explicitly."
    }
}

function Get-AgentViteCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepoRoot
    )

    $frontendRoot = Join-Path $RepoRoot "output_layer\frontend"
    $candidates = @(
        (Join-Path $frontendRoot "node_modules\.bin\vite.cmd"),
        (Join-Path $frontendRoot "node_modules\.bin\vite")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }

    throw "Unable to find the local Vite executable. Run npm install in output_layer/frontend first."
}

function Get-AgentNpm {
    $candidates = @(
        (Get-Command npm.cmd -ErrorAction SilentlyContinue),
        (Get-Command npm -ErrorAction SilentlyContinue)
    )

    foreach ($candidate in $candidates) {
        if ($candidate) {
            return $candidate.Source
        }
    }

    throw "Unable to find npm. Install Node.js and ensure npm is available on PATH."
}

function Initialize-AgentRuntimeEnv {
    param(
        [Parameter(Mandatory = $true)]
        [string]$RepoRoot
    )

    $env:PYTHONPATH = $RepoRoot
    if (-not $env:REDIS_URL) {
        $env:REDIS_URL = "redis://127.0.0.1:6380/15"
    }
    if (-not $env:PREFER_REDIS) {
        $env:PREFER_REDIS = "true"
    }
}
