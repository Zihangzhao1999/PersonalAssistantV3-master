$ErrorActionPreference = "Stop"

$helpers = Join-Path $PSScriptRoot "runtime_helpers.ps1"
. $helpers

$root = Split-Path -Parent $PSScriptRoot
$frontend = Join-Path $root "output_layer\frontend"
$vite = Get-AgentViteCommand -RepoRoot $root

Set-Location $frontend
& $vite --host 127.0.0.1 --port 3000
