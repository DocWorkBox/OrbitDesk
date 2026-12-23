$ErrorActionPreference='Stop'
$folder=Join-Path $PSScriptRoot '.build'
[void](New-Item -ItemType Directory -Path $folder -Force)
$bin=Join-Path $folder 'TestStorage.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 "/out:$bin" "$PSScriptRoot\OrbitFolders.cs" "$PSScriptRoot\TestStorage.cs"
if($LASTEXITCODE -ne 0){throw 'Storage test compilation failed'}
& $bin
if($LASTEXITCODE -ne 0){throw "Storage tests failed $LASTEXITCODE"}
