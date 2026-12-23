$ErrorActionPreference='Stop'
$fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$dest=Join-Path $PSScriptRoot '.build'
[void][System.IO.Directory]::CreateDirectory($dest)
$out=Join-Path $dest 'TestSpeaker.exe'
& "$fw\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 /r:System.Web.Extensions.dll "/out:$out" "$PSScriptRoot\SpeakerFlow.cs" "$PSScriptRoot\TestSpeaker.cs"
if($LASTEXITCODE -ne 0){throw 'Speaker flow test compilation failed'}
& $out
if($LASTEXITCODE -ne 0){throw 'Speaker flow test failed'}
