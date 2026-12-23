$ErrorActionPreference='Stop'
$fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$dest=Join-Path $PSScriptRoot '.build'
[void][System.IO.Directory]::CreateDirectory($dest)
$out=Join-Path $dest 'TestVoicePulse.exe'
& "$fw\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 /r:System.Windows.Forms.dll "/out:$out" "$PSScriptRoot\VoicePulse.cs" "$PSScriptRoot\TestVoicePulse.cs"
if($LASTEXITCODE -ne 0){throw 'Voice pulse test compilation failed'}
& $out
if($LASTEXITCODE -ne 0){throw 'Voice pulse test failed'}
