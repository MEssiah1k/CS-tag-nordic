param(
    [Parameter(Mandatory)][string]$InitiatorSerial,
    [Parameter(Mandatory)][string]$ReflectorSerial,
    [string]$Nrfutil = 'C:\nrfutil\nrfutil.exe'
)
$ErrorActionPreference = 'Stop'
if ($InitiatorSerial -eq $ReflectorSerial) { throw 'Use two distinct DK serial numbers.' }
$images = @("$PSScriptRoot\bin\initiator\merged.hex", "$PSScriptRoot\bin\reflector\merged.hex")
$serials = @($InitiatorSerial, $ReflectorSerial)
foreach ($image in $images) {
    if (!(Test-Path -LiteralPath $image -PathType Leaf)) { throw "Missing role image: $image" }
}
for ($i = 0; $i -lt 2; $i++) {
    & $Nrfutil device program --serial-number $serials[$i] --firmware $images[$i]
    if ($LASTEXITCODE -ne 0) { throw "Programming failed: $($serials[$i])" }
}
& $Nrfutil device reset --serial-number "$InitiatorSerial,$ReflectorSerial"
if ($LASTEXITCODE -ne 0) { throw 'Reset failed' }
