$ErrorActionPreference='Stop'
$folder=Join-Path $PSScriptRoot ('.build\native-kit-check-'+[Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($folder)
$assets=Join-Path $folder 'engine\_internal\OrbitDesk\band\assets'
[void][IO.Directory]::CreateDirectory($assets)
[IO.File]::WriteAllText((Join-Path $folder 'test-sandbox'),'local test folder')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'band\assets\OrbitPet-V1.rpk') -Destination $assets
$bin=Join-Path $folder 'TestPhoneKit.exe'
$artifact=Join-Path $PSScriptRoot '..\outputs\OrbitPhone-0.6.0-lab.apk'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 /r:System.Security.dll "/out:$bin" "/resource:$artifact,Orbit.Phone.Lab" "$PSScriptRoot\PhoneKit.cs" "$PSScriptRoot\TestPhoneKit.cs"
if($LASTEXITCODE -ne 0){throw 'Phone kit test compilation failed'}
& $bin
if($LASTEXITCODE -ne 0){throw "Phone kit checks failed $LASTEXITCODE"}
