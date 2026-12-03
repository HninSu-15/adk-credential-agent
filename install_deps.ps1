# Installs the demo dependencies into the project venv.
# Uses D: for pip's temp dir and cache to keep C: free.
$root = 'd:\adk_credential_agent'
Set-Location $root

$env:TMP = Join-Path $root '.tmp'
$env:TEMP = $env:TMP
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
New-Item -ItemType Directory -Force -Path $env:TMP | Out-Null

$py = Join-Path $root '.venv\Scripts\python.exe'
$log = Join-Path $root 'pip_install.log'

& $py -m pip install -r (Join-Path $root 'requirements.txt') --no-cache-dir --progress-bar off *> $log
$code = $LASTEXITCODE

if ($code -eq 0) { 'INSTALL_OK' } else { "INSTALL_FAILED_EXIT_$code" }
& $py -m pip show google-adk 2>$null | Select-String -Pattern '^(Name|Version):'
& $py -m pip show litellm 2>$null | Select-String -Pattern '^(Name|Version):'
