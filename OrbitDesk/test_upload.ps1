$ErrorActionPreference='Stop'
$folder=Join-Path $PSScriptRoot '.build'
[void][IO.Directory]::CreateDirectory($folder)
$bin=Join-Path $folder 'TestUploadPipe.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 "/out:$bin" "$PSScriptRoot\UploadPipe.cs" "$PSScriptRoot\TestUploadPipe.cs"
if($LASTEXITCODE -ne 0){throw 'Upload test compilation failed'}
& $bin
if($LASTEXITCODE -ne 0){throw "Upload progress checks failed $LASTEXITCODE"}
