$ErrorActionPreference = 'Stop'
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$exe = Join-Path $PSScriptRoot 'WebMeter.exe'
$priorTemp,$priorTmp = $env:TEMP,$env:TMP
try {
    $env:TEMP = $env:TMP = $PSScriptRoot
    . "$PSScriptRoot\..\..\..\OrbitDesk\compiler.ps1"
    & $orbitCompiler @orbitCompilerArgs /nologo /codepage:65001 /platform:x64 /target:exe /optimize+ /debug- "/out:$exe" "$PSScriptRoot\WebMeter.cs" "$PSScriptRoot\..\DockTarget.cs"
    if($LASTEXITCODE -ne 0){throw 'WebMeter compile failed'}
    & $exe --self-test
    if($LASTEXITCODE -ne 0){throw 'WebMeter self-test failed'}
} finally {
    $env:TEMP,$env:TMP = $priorTemp,$priorTmp
}
