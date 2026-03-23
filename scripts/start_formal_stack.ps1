$ErrorActionPreference = "Stop"

$helpers = Join-Path $PSScriptRoot "runtime_helpers.ps1"
. $helpers

$root = Split-Path -Parent $PSScriptRoot
$python = Get-AgentPython -RepoRoot $root
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"

& $python (Join-Path $PSScriptRoot "formal_stack.py") start-apis
exit $LASTEXITCODE
