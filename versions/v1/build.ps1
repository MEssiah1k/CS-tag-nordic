param(
    [string]$Root = (Split-Path (Split-Path $PSScriptRoot)),
    [string]$Nrfutil = 'C:\nrfutil\nrfutil.exe'
)
$ErrorActionPreference = 'Stop'
& $Nrfutil sdk-manager toolchain launch --ncs-version v3.1.0 --install-dir "$Root\ncs" --chdir "$Root\ncs\v3.1.0" -- west build -p auto -b nrf54l15dk/nrf54l15/cpuapp -d "$Root\build\tag-v1" "$PSScriptRoot\firmware"
if ($LASTEXITCODE -ne 0) { throw "V1 build failed: $LASTEXITCODE" }
Copy-Item "$Root\build\tag-v1\merged.hex", "$Root\build\tag-v1\firmware\zephyr\zephyr.elf" -Destination "$PSScriptRoot\bin"
