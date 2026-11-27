param(
    [ValidateSet('official-initiator','official-reflector','mode2-initiator','mode2-reflector')]
    [string]$Target = 'mode2-initiator'
)
$ErrorActionPreference = 'Stop'
$root = 'D:\cs-test-mode'
$nrf = 'C:\nrfutil\nrfutil.exe'
$westArgs = @('sdk-manager','toolchain','launch','--ncs-version','v3.1.0','--install-dir',"$root\ncs",'--chdir',"$root\ncs\v3.1.0",'--','west','build','-b','nrf54l15dk/nrf54l15/cpuapp','-d',"$root\build\$Target")
if ($Target.StartsWith('official-')) {
    $role = $Target.Substring(9)
    $westArgs += "$root\zephyr\samples\bluetooth\channel_sounding\cs_test\$role"
    $westArgs += @('--','-DCONFIG_BT_CTLR_CHANNEL_SOUNDING_TEST=y','-DCONFIG_UART_CONSOLE=y')
} else {
    $roleNumber = if ($Target.EndsWith('initiator')) { '0' } else { '1' }
    $westArgs += @("$root\cs_mode2",'--',"-DCS_ROLE=$roleNumber")
}
& $nrf @westArgs
exit $LASTEXITCODE
