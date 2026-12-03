param(
    [string]$Root = (Split-Path (Split-Path $PSScriptRoot)),
    [string]$Nrfutil = 'C:\nrfutil\nrfutil.exe'
)
$ErrorActionPreference = 'Stop'
$build = Join-Path $Root 'build\tag-v1-mod'
& $Nrfutil sdk-manager toolchain launch --ncs-version v3.1.0 --install-dir "$Root\ncs" --chdir "$Root\ncs\v3.1.0" -- west build -b nrf54l15dk/nrf54l15/cpuapp -d $build "$PSScriptRoot\firmware"
if ($LASTEXITCODE -ne 0) { throw "V1-mod build failed: $LASTEXITCODE" }
New-Item -ItemType Directory -Path "$PSScriptRoot\bin" -Force | Out-Null
Copy-Item "$build\merged.hex", "$build\firmware\zephyr\zephyr.elf" -Destination "$PSScriptRoot\bin"
