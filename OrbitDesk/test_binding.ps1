$ErrorActionPreference="Stop"
$folder=Join-Path $PSScriptRoot '.build'
[void](New-Item -ItemType Directory -Path $folder -Force)
$bin=Join-Path $folder 'TestBinding.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 /r:System.Windows.Forms.dll /r:System.Drawing.dll "/out:$bin" "$PSScriptRoot\TestBinding.cs" "$PSScriptRoot\Night.cs" "$PSScriptRoot\..\work\ptt\webdot\BindingHeader.cs"
if($LASTEXITCODE -ne 0){throw 'Binding surface test compilation failed'}
& $bin
if($LASTEXITCODE -ne 0){throw "Binding checks failed $LASTEXITCODE"}
