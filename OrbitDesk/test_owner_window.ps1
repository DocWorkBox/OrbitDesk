$ErrorActionPreference='Stop'
$dir=Join-Path $PSScriptRoot '.build'
if(!(Test-Path -LiteralPath $dir)){[void](New-Item -ItemType Directory -Path $dir)}
$test=Join-Path $dir ('owner-window-'+[Guid]::NewGuid().ToString("N"))
[void](New-Item -ItemType Directory -Path $test)
$exe=Join-Path $test 'TestOwnerWindow.exe'
$sdk=Join-Path $dir 'wheelhouse-312\microsoft.web.webview2.1.0.3719.77.nupkg'
if((Get-FileHash -LiteralPath $sdk).Hash -ne '2f6be3a10a1a8d6d1fde986af4131dab344f8181fffe75590824e0f4b037ed73'){throw 'SDK hash mismatch'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::OpenRead($sdk)
try{
    foreach($file in @('Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll')){
        [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry("lib/net462/"+$file),(Join-Path $test $file))
    }
}finally{$archive.Dispose()}
. "$PSScriptRoot\compiler.ps1"
& $orbitCompiler @orbitCompilerArgs /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- "/out:$exe" /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$test\Microsoft.Web.WebView2.Core.dll" "/r:$test\Microsoft.Web.WebView2.WinForms.dll" "$PSScriptRoot\OwnerWindow.cs" "$PSScriptRoot\Night.cs" "$PSScriptRoot\OrbitFolders.cs" "$PSScriptRoot\TestOwnerWindow.cs"
if($LASTEXITCODE -ne 0){throw 'Owner window build failed'}
& $exe
if($LASTEXITCODE -ne 0){throw 'Owner window test failed'}
