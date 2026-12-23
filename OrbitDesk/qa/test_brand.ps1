param([Parameter(Mandatory=$true)][string]$Portable,[Parameter(Mandatory=$true)][string]$Installer)
$ErrorActionPreference='Stop'
$src=Split-Path -Parent $PSScriptRoot
$dist=Join-Path $src ('.build\icon-test-'+[guid]::NewGuid().ToString('N').Substring(0,12))
[void](New-Item -ItemType Directory -Path $dist)
. "$src\compiler.ps1"
& $orbitCompiler @orbitCompilerArgs /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- "/out:$dist\TestBrand.exe" "/resource:$src\brand\OrbitDesk.ico,Orbit.Brand" /r:System.Windows.Forms.dll /r:System.Drawing.dll "$src\Night.cs" "$PSScriptRoot\TestBrand.cs"
if($LASTEXITCODE -ne 0){throw "Could not compile TestBrand"}
& "$dist\TestBrand.exe" "$src\brand\OrbitDesk.ico" (Resolve-Path -LiteralPath $Portable).Path (Resolve-Path -LiteralPath $Installer).Path "$dist\icons.png"
if($LASTEXITCODE -ne 0){throw "Icon test failed"}
"ICONS=$dist\icons.png"
