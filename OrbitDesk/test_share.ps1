$ErrorActionPreference='Stop'
$work=Join-Path $PSScriptRoot '.build\share-test'
[void](New-Item -ItemType Directory -Path $work -Force)
& "$PSScriptRoot\prepare_qr.ps1" -Destination $work
$bin=Join-Path $work 'TestBandShare.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /debug- /optimize+ /codepage:65001 /r:System.Security.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll "/r:$work\zxing.dll" "/out:$bin" "$PSScriptRoot\OrbitFolders.cs" "$PSScriptRoot\BandVault.cs" "$PSScriptRoot\BandShare.cs" "$PSScriptRoot\ConfirmBandShare.cs" "$PSScriptRoot\Night.cs" "$PSScriptRoot\TestBandShare.cs"
if($LASTEXITCODE -ne 0){throw 'Share checks did not compile'}
& $bin
if($LASTEXITCODE -ne 0){throw 'Local share checks failed'}
