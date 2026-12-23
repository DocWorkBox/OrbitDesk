$repo=Split-Path -Parent $PSScriptRoot
$ErrorActionPreference='Stop'
$dir=Join-Path $repo '.build'
if(!(Test-Path -LiteralPath $dir)){[void](New-Item -ItemType Directory -Path $dir)}
$test=Join-Path $dir ('owner-window-'+[Guid]::NewGuid().ToString("N"))
[void](New-Item -ItemType Directory -Path $test)
$exe=Join-Path $test 'TestOwnerSurface.exe'
$sdk=Join-Path $dir 'wheelhouse-312\microsoft.web.webview2.1.0.3719.77.nupkg'
if((Get-FileHash -LiteralPath $sdk).Hash -ne '2f6be3a10a1a8d6d1fde986af4131dab344f8181fffe75590824e0f4b037ed73'){throw 'SDK hash mismatch'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::OpenRead($sdk)
try{
    foreach($file in @('Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll')){
        [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry("lib/net462/"+$file),(Join-Path $test $file))
    }
    [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry('runtimes/win-x64/native/WebView2Loader.dll'),(Join-Path $test 'WebView2Loader.dll'))
}finally{$archive.Dispose()}
$text=[IO.File]::ReadAllText((Join-Path $repo 'OwnerWindow.cs'),[Text.Encoding]::UTF8)
$text=$text.Replace('account.xiaomi.com','account.orbit.invalid').Replace('core.Navigate(address);','OwnerSurfaceLab.Guard(core,page);core.Navigate(address);')
$text=$text.Replace('sealed class OwnerWindow : Form {','sealed class OwnerWindow : Form { protected override bool ShowWithoutActivation { get { return true; } }')
if($text.Contains('xiaomi.com') -or !$text.Contains('account.orbit.invalid') -or !$text.Contains('OwnerSurfaceLab.Guard') -or !$text.Contains('ShowWithoutActivation')){throw 'Unexpected source'}
[IO.File]::WriteAllText((Join-Path $test 'Fixture.cs'),$text,[Text.UTF8Encoding]::new($false))
$desk=[IO.File]::ReadAllText((Join-Path $repo 'Desk.cs'),[Text.Encoding]::UTF8)
$begin=$desk.IndexOf('    void Receive(')
if($begin -lt 0){$begin=$desk.IndexOf('    async void Receive(')}
$end=$desk.IndexOf('    internal static byte[] LocalFinish(')
if($begin -lt 0 -or $end -le $begin){throw 'Cannot locate production receiver'}
$hostText=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'TestOwnerSurface.cs'),[Text.Encoding]::UTF8)
$hostText=$hostText.Replace('// Production Receive goes here',$desk.Substring($begin,$end-$begin))
[IO.File]::WriteAllText((Join-Path $test 'Test.cs'),$hostText,[Text.UTF8Encoding]::new($false))
. "$repo\compiler.ps1"
& $orbitCompiler @orbitCompilerArgs /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- "/out:$exe" /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$test\Microsoft.Web.WebView2.Core.dll" "/r:$test\Microsoft.Web.WebView2.WinForms.dll" "$test\Fixture.cs" "$repo\Night.cs" "$repo\OrbitFolders.cs" "$test\Test.cs"
if($LASTEXITCODE -ne 0){throw 'Owner window build failed'}
$start=[Diagnostics.ProcessStartInfo]::new($exe)
$start.WorkingDirectory=$test
$start.UseShellExecute=$false
$start.CreateNoWindow=$true
$start.WindowStyle='Hidden'
$start.RedirectStandardOutput=$true
$start.RedirectStandardError=$true
$start.StandardOutputEncoding=[Text.Encoding]::UTF8
$start.EnvironmentVariables['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS']='--disable-background-networking --disable-component-update --no-first-run --no-default-browser-check --host-resolver-rules="MAP * ~NOTFOUND"'
$start.EnvironmentVariables.Remove('WEBVIEW2_USER_DATA_FOLDER')
foreach($key in @('LOCALAPPDATA','USERPROFILE','APPDATA','HOME','TMP','TEMP')){$start.EnvironmentVariables[$key]=$test}
$p=[Diagnostics.Process]::Start($start)
try{
    if(!$p.WaitForExit(45000)){throw 'Owner window test timeout'}
    $p.StandardOutput.ReadToEnd()
    $p.StandardError.ReadToEnd()
    if($p.ExitCode -ne 0){throw 'Owner window test failed'}
    'PASS private WebView2 redirect, page ready, disposal, no network'
}finally{$p.Dispose()}
