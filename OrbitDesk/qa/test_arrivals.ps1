$ErrorActionPreference="Stop"
$src=Join-Path (Split-Path (Split-Path $PSScriptRoot)) "work\ptt"
$dir=Join-Path $env:TEMP ("orbit-arrival-test-"+[guid]::NewGuid().ToString("N"))
[void](New-Item -ItemType Directory -Path $dir)
$exe=Join-Path $dir "CheckArrival.exe"
try {
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- "/out:$exe" /main:TestArrivals "$PSScriptRoot\TestArrivals.cs" "$src\DockArrival.cs" "$src\DotCallMeter.cs" "$src\DockTarget.cs"
    if($LASTEXITCODE -ne 0){throw "Could not build audio notification checks"}
    & $exe
    if($LASTEXITCODE -ne 0){throw "Audio notification tests failed"}
} finally {
    if(Test-Path -LiteralPath $exe -PathType Leaf){Remove-Item -LiteralPath $exe}
    Remove-Item -LiteralPath $dir
}
