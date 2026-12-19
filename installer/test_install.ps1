$setup = "C:\Users\kalin\Downloads\Extracted\Extracted\output\NovaVoiceAssistant-Setup.exe"
$args = @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/TASKS=desktopicon", "/LOG=C:\Users\kalin\Downloads\Extracted\Extracted\installer\install.log")
$p = Start-Process -FilePath $setup -ArgumentList $args -Wait -PassThru
"INSTALL_EXIT:" + $p.ExitCode | Out-File -FilePath "C:\Users\kalin\Downloads\Extracted\Extracted\installer\install_result.txt" -Encoding ascii
