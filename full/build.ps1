param(
    [string]$Root = 'D:\cs-test-mode',
    [string]$Nrfutil = 'C:\nrfutil\nrfutil.exe'
)
$ErrorActionPreference = 'Stop'
& $Nrfutil sdk-manager toolchain launch --ncs-version v3.1.0 --install-dir "$Root\ncs" --chdir "$Root\ncs\v3.1.0" -- west build -b nrf54l15dk/nrf54l15/cpuapp -d "$Root\build\mode2-full" "$PSScriptRoot\firmware"
exit $LASTEXITCODE
