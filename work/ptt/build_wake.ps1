$ErrorActionPreference = 'Stop'
$priorTmp = $env:TMP
$priorTemp = $env:TEMP
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:TMP = $PSScriptRoot
    $env:TEMP = $PSScriptRoot
    $fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
    $meta="C:\Program Files (x86)\Windows Kits\10\UnionMetadata\10.0.26100.0\Windows.winmd"
    $winrt=@("/r:$meta","/r:$fw\System.Runtime.dll","/r:$fw\System.Runtime.InteropServices.WindowsRuntime.dll","/r:$fw\System.Runtime.WindowsRuntime.dll","/r:$fw\System.Threading.Tasks.dll")
    . "$PSScriptRoot\..\..\OrbitDesk\compiler.ps1"
    & $orbitCompiler @orbitCompilerArgs /nologo /platform:x64 /target:exe /main:DockWakeInput /codepage:65001 /optimize+ /debug- /out:DockWakeInput.exe DockInput.cs DockWakeInput.cs DockAccess.cs "$PSScriptRoot\DockTarget.cs" @winrt
    if ($LASTEXITCODE -ne 0) { throw 'Could not compile DockWakeInput' }
    & '.\DockWakeInput.exe' --self-test
    if ($LASTEXITCODE -ne 0) { throw "DockWakeInput offline self-test failed ($LASTEXITCODE)" }
} finally {
    $env:TMP = $priorTmp
    $env:TEMP = $priorTemp
    Pop-Location
}
