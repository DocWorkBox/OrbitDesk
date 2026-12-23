$ErrorActionPreference='Stop'
$fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$dest=Join-Path $PSScriptRoot '.build'
[void][System.IO.Directory]::CreateDirectory($dest)
$out=Join-Path $dest 'TestDotGate.exe'
& "$fw\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 "/out:$out" "$PSScriptRoot\..\work\ptt\webdot\DotMediaGate.cs" "$PSScriptRoot\TestDotGate.cs"
if($LASTEXITCODE -ne 0){throw 'Dot gate test compilation failed'}
& $out
if($LASTEXITCODE -ne 0){throw 'Dot gate test failed'}
