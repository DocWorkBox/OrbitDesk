$ErrorActionPreference="Stop"
$folder=Join-Path $PSScriptRoot '.build'
[void](New-Item -ItemType Directory -Path $folder -Force)
$bin=Join-Path $folder 'TestPanel.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /define:ORBIT_TEST_SIGNAL /codepage:65001 /r:System.Security.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll "/out:$bin" "$PSScriptRoot\PanelSignal.cs" "$PSScriptRoot\TestPanel.cs" "$PSScriptRoot\Night.cs" "$PSScriptRoot\..\work\ptt\webdot\CallPanel.cs"
if($LASTEXITCODE -ne 0){throw 'Panel test compilation failed'}
& $bin
if($LASTEXITCODE -ne 0){throw "Panel checks failed $LASTEXITCODE"}
