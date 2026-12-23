$ErrorActionPreference = 'Stop'
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$meta = "C:\Program Files (x86)\Windows Kits\10\UnionMetadata\10.0.26100.0\Windows.winmd"
$env:TEMP = $PSScriptRoot
$env:TMP = $PSScriptRoot
$exe = Join-Path $PSScriptRoot 'DockKeys.exe'
. "$PSScriptRoot\..\..\OrbitDesk\compiler.ps1"
& $orbitCompiler @orbitCompilerArgs /nologo /codepage:65001 /platform:x64 /target:exe /optimize+ /debug- "/out:$exe" "/r:$meta" "/r:$fw\System.Runtime.dll" "/r:$fw\System.Runtime.InteropServices.WindowsRuntime.dll" "/r:$fw\System.Runtime.WindowsRuntime.dll" "/r:$fw\System.Threading.Tasks.dll" "$PSScriptRoot\DockKeys.cs" "$PSScriptRoot\DockTarget.cs"
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
& $exe --self-test
if($LASTEXITCODE -ne 0){exit $LASTEXITCODE}
