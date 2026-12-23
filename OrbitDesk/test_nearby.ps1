$ErrorActionPreference='Stop'
$fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$dest=Join-Path $PSScriptRoot '.build'
[void][System.IO.Directory]::CreateDirectory($dest)
$out=Join-Path $dest 'TestNearby.exe'
$meta="C:\Program Files (x86)\Windows Kits\10\UnionMetadata\10.0.26100.0\Windows.winmd"
$winrt=@("/r:$meta","/r:$fw\System.Runtime.dll","/r:$fw\System.Runtime.InteropServices.WindowsRuntime.dll","/r:$fw\System.Runtime.WindowsRuntime.dll","/r:$fw\System.Threading.Tasks.dll")
& "$fw\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 "/out:$out" "$PSScriptRoot\NearbyProbe.cs" "$PSScriptRoot\TestNearby.cs" @winrt
if($LASTEXITCODE -ne 0){throw 'Nearby probe test compilation failed'}
& $out
if($LASTEXITCODE -ne 0){throw 'Nearby probe test failed'}
