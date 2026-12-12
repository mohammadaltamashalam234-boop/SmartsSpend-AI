# Convenience: lets you run .\start.ps1 from this folder. The real launcher lives in the project root.
& (Join-Path (Split-Path $PSScriptRoot -Parent) 'start.ps1') @args
exit $LASTEXITCODE
