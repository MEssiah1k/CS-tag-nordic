param(
    [string]$InitiatorSerial = '001057777779',
    [string]$ReflectorSerial = '001057733221',
    [string]$Nrfutil = 'C:\nrfutil\nrfutil.exe'
)
$ErrorActionPreference = 'Stop'
if ($InitiatorSerial -eq $ReflectorSerial) { throw 'Provide two distinct board serial numbers.' }
$images = @("$PSScriptRoot\bin\initiator\merged.hex", "$PSScriptRoot\bin\reflector\merged.hex")
foreach ($image in $images) { Resolve-Path -LiteralPath $image -ErrorAction Stop | Out-Null }
$serials = @($InitiatorSerial, $ReflectorSerial)
for ($index = 0; $index -lt $images.Count; $index++) {
    & $Nrfutil device program --serial-number $serials[$index] --firmware $images[$index]
    if ($LASTEXITCODE -ne 0) { throw "Programming failed for $($serials[$index])." }
}
& $Nrfutil device reset --serial-number ($serials -join ',')
if ($LASTEXITCODE -ne 0) { throw 'Reset failed.' }
