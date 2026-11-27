param(
    [string]$Hex = "$PSScriptRoot\bin\merged.hex",
    [string]$InitiatorSerial = '001057777779',
    [string]$ReflectorSerial = '001057733221',
    [string]$Nrfutil = 'C:\nrfutil\nrfutil.exe'
)
$ErrorActionPreference = 'Stop'
foreach ($boardSerial in @($InitiatorSerial, $ReflectorSerial)) {
    & $Nrfutil device program --serial-number $boardSerial --firmware $Hex
    if ($LASTEXITCODE -ne 0) { throw "Programming failed: $boardSerial" }
}
& $Nrfutil device reset --serial-number "$InitiatorSerial,$ReflectorSerial"
if ($LASTEXITCODE -ne 0) { throw 'Reset failed' }
