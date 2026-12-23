$ErrorActionPreference = 'Stop'
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$env:TEMP = $PSScriptRoot
$env:TMP = $PSScriptRoot
$exe = Join-Path $PSScriptRoot 'DotCallActivity.exe'
. "$PSScriptRoot\..\..\OrbitDesk\compiler.ps1"
& $orbitCompiler @orbitCompilerArgs /nologo /codepage:65001 /platform:x64 /target:exe /optimize+ /debug- "/out:$exe" "$PSScriptRoot\DotCallMeter.cs" "$PSScriptRoot\DockArrival.cs" "$PSScriptRoot\DockTarget.cs"
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
& $exe --self-test
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
