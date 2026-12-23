$ErrorActionPreference='Stop'
$hostSources=Join-Path $PSScriptRoot '..\..\work\ptt\webdot'
$out=Join-Path $PSScriptRoot '..\.build\TestMeterStop.exe'
[void][System.IO.Directory]::CreateDirectory((Split-Path $out -Parent))
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /optimize+ /debug- /codepage:65001 /main:TestMeterStop "/out:$out" "$hostSources\WebMeter.cs" "$hostSources\..\DockTarget.cs" "$PSScriptRoot\TestMeterStop.cs"
if($LASTEXITCODE -ne 0){throw 'Meter shutdown test compilation failed'}
Push-Location -LiteralPath (Join-Path $PSScriptRoot '..\..')
try {
    python -B -m OrbitDesk.qa.meter_stop
    if($LASTEXITCODE -ne 0){throw 'Meter shutdown test failed'}
} finally { Pop-Location }
