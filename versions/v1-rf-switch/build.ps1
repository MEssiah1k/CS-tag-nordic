param(
    [ValidateSet('initiator', 'reflector', 'both')][string]$Role = 'both',
    [string]$InitiatorOverlay,
    [switch]$CompileCheck,
    [string]$Root = (Split-Path (Split-Path $PSScriptRoot)),
    [string]$Toolchain = "$Root\ncs\toolchains\b8b84efebd"
)
$ErrorActionPreference = 'Stop'
$roles = if ($Role -eq 'both') { @('initiator', 'reflector') } else { @($Role) }
if ($CompileCheck -and ($InitiatorOverlay -or $Role -eq 'reflector')) {
    throw 'Use -CompileCheck for the initiator with the emulated overlay.'
}
if ($roles -contains 'initiator') {
    if ($CompileCheck) {
        $InitiatorOverlay = "$PSScriptRoot\firmware\boards\compile-check.overlay"
    } elseif (!$InitiatorOverlay) {
        throw 'Provide -InitiatorOverlay for the actual SELECT wiring.'
    }
    $overlay = (Resolve-Path -LiteralPath $InitiatorOverlay).Path.Replace('\', '/')
    if (!$CompileCheck -and (Get-Content -Raw -LiteralPath $overlay) -match 'zephyr,gpio-emul') {
        throw 'An emulated overlay requires -CompileCheck.'
    }
}
$env:PATH = "$Toolchain\mingw64\bin;$Toolchain\bin;$Toolchain\opt\bin;$Toolchain\opt\bin\Scripts;$env:PATH"
$env:ZEPHYR_TOOLCHAIN_VARIANT = 'zephyr'
$env:ZEPHYR_SDK_INSTALL_DIR = "$Toolchain\opt\zephyr-sdk"
foreach ($side in $roles) {
    $simulation = $side -eq 'initiator' -and $CompileCheck
    $target = if ($simulation) { 'initiator-compile-check' } else { $side }
    $output = Join-Path $Root "build\tag-v1-rf-switch-$target"
    $cmake = @()
    if ($side -eq 'initiator') {
        $conf = "$PSScriptRoot\firmware\configs\initiator.conf".Replace('\', '/')
        if ($simulation) {
            $conf += ';' + "$PSScriptRoot\firmware\configs\compile-check.conf".Replace('\', '/')
        }
        $cmake = @('--', "-DEXTRA_CONF_FILE=$conf", "-DDTC_OVERLAY_FILE=$overlay")
    }
    Push-Location "$Root\ncs\v3.1.0"
    try {
        & "$Toolchain\opt\bin\python.exe" -m west build -p always -b nrf54l15dk/nrf54l15/cpuapp -d $output "$PSScriptRoot\firmware" @cmake
        if ($LASTEXITCODE -ne 0) { throw "V1-rf-switch $side build failed ($LASTEXITCODE)" }
    } finally { Pop-Location }
    if ($simulation) { continue }
    $bin = Join-Path $PSScriptRoot "bin\$side"
    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    Copy-Item -LiteralPath "$output\merged.hex","$output\firmware\zephyr\zephyr.elf" -Destination $bin
    if ($side -eq 'initiator') {
        Copy-Item -LiteralPath $overlay -Destination "$bin\rf-switch.overlay"
    }
}
