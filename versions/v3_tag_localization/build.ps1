param(
    [ValidateSet('initiator', 'reflector', 'both')][string]$Role = 'both',
    [ValidateSet(1, 2, 4, 10)][int]$SwitchUs = 2,
    [string]$ReflectorOverlay,
    [switch]$ReflectorCompileCheck,
    [string]$Root = (Split-Path (Split-Path $PSScriptRoot)),
    [string]$Toolchain = "$Root\ncs\toolchains\b8b84efebd"
)
$ErrorActionPreference = 'Stop'
$roles = if ($Role -eq 'both') { @('initiator', 'reflector') } else { @($Role) }
if ($roles -contains 'reflector') {
    if ($ReflectorCompileCheck) {
        if ($ReflectorOverlay) { throw 'Choose a real overlay or the reflector compile check.' }
        $ReflectorOverlay = "$PSScriptRoot\evidence\reflector-gpio-emul.overlay"
    } elseif (!$ReflectorOverlay) { throw 'Provide -ReflectorOverlay for the measured RF switch wiring.' }
    $overlay = (Resolve-Path -LiteralPath $ReflectorOverlay).Path.Replace('\', '/')
}
$env:PATH = "$Toolchain\mingw64\bin;$Toolchain\bin;$Toolchain\opt\bin;$Toolchain\opt\bin\Scripts;$env:PATH"
$env:ZEPHYR_TOOLCHAIN_VARIANT = 'zephyr'
$env:ZEPHYR_SDK_INSTALL_DIR = "$Toolchain\opt\zephyr-sdk"
foreach ($side in $roles) {
    $roleId = [int]($side -eq 'reflector')
    $output = Join-Path $Root "build\tag-v3-$side"
    if ($roleId -and $ReflectorCompileCheck) { $output += "-compile-check" }
    $configFile = "$PSScriptRoot\firmware\configs\$side.conf".Replace('\', '/')
    $cmake = @("-DEXTRA_CONF_FILE=$configFile", "-Dfirmware_CS_ROLE=$roleId", "-Dfirmware_CS_T_SW=$SwitchUs")
    if ($roleId) { $cmake += "-DDTC_OVERLAY_FILE=$overlay" }
    Push-Location "$Root\ncs\v3.1.0"
    try {
        & "$Toolchain\opt\bin\python.exe" -m west build -p always -b nrf54l15dk/nrf54l15/cpuapp -d $output "$PSScriptRoot\firmware" -- @cmake
    } finally { Pop-Location }
    if ($LASTEXITCODE -ne 0) { throw "V3 $side build failed ($LASTEXITCODE)" }
    if ($roleId -and $ReflectorCompileCheck) { continue }
    $bin = Join-Path $PSScriptRoot "bin\$side"
    New-Item -ItemType Directory -Force $bin | Out-Null
    Copy-Item "$output\merged.hex", "$output\firmware\zephyr\zephyr.elf" -Destination $bin
    if ($roleId) { Copy-Item -LiteralPath $overlay -Destination "$bin\rf-switch.overlay" }
}





