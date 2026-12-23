$ErrorActionPreference='Stop'
$src=Split-Path -Parent $PSScriptRoot
$dot=Join-Path (Split-Path -Parent $src) 'work\ptt\webdot'
$dist=Join-Path $src ('.build\window-art-'+[guid]::NewGuid().ToString('N').Substring(0,12))
[void](New-Item -ItemType Directory -Path $dist)
$fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$meta="C:\Program Files (x86)\Windows Kits\10\UnionMetadata\10.0.26100.0\Windows.winmd"
$winrt=@("/r:$meta","/r:$fw\System.Runtime.dll","/r:$fw\System.Runtime.InteropServices.WindowsRuntime.dll","/r:$fw\System.Runtime.WindowsRuntime.dll","/r:$fw\System.Threading.Tasks.dll")
$sdk=Join-Path $src '.build\wheelhouse-312\microsoft.web.webview2.1.0.3719.77.nupkg'
if((Get-FileHash -LiteralPath $sdk).Hash -ne '2f6be3a10a1a8d6d1fde986af4131dab344f8181fffe75590824e0f4b037ed73'){throw 'Wrong WebView2 SDK'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive=[IO.Compression.ZipFile]::OpenRead($sdk)
try{
    foreach($file in 'Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll'){
        [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry("lib/net462/"+$file),(Join-Path $dist $file))
    }
}finally{$archive.Dispose()}
& "$src\prepare_qr.ps1" -Destination $dist
Copy-Item -LiteralPath "$dot\identity.js" -Destination $dist
# This throwaway test build can only capture the app's two consent dialogs and
# return Cancel. No Show/ShowDialog, radio access or form submission is needed.
$code=[IO.File]::ReadAllText("$src\Desk.cs")
foreach($key in 'dlg','d'){
    $needle="$key.ShowDialog(this)==DialogResult.OK"
    if(!$code.Contains($needle)){throw "Review test fixture: $key"}
    $code=$code.Replace($needle,"AcceptanceWindows.CaptureOnly($key)==DialogResult.OK")
}
[IO.File]::WriteAllText("$dist\DesktopDialogs.cs",$code,[Text.Encoding]::UTF8)
$extra=@('/r:Microsoft.CSharp.dll','/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll',
    "$src\Setup.cs","$dot\Setup.cs","$dot\Shared.cs","$dot\BindingHeader.cs","$dot\BindingCheck.cs",
    "$dot\CallPanel.cs","$dot\Voice.cs","$dot\DotMediaGate.cs","$dot\..\DockTarget.cs","$PSScriptRoot\AcceptanceWindows.cs")
. "$src\compiler.ps1"
& $orbitCompiler @orbitCompilerArgs /nologo "/resource:$src\.build\type\MiSans-Regular.ttf,Orbit.MiSans" "/resource:$src\ui\flash-yellow.png,Orbit.Shell" "/resource:$src\.build\type\idle.png,Orbit.Face.idle" "/resource:$src\.build\type\thinking.png,Orbit.Face.thinking" "/resource:$src\.build\type\working.png,Orbit.Face.working" "/resource:$src\.build\type\done.png,Orbit.Face.done" "/resource:$src\.build\type\interrupted.png,Orbit.Face.interrupted" /platform:x64 /target:exe /main:AcceptanceWindows /codepage:65001 /optimize+ /debug- "/out:$dist\AcceptanceWindows.exe" "/win32icon:$src\brand\OrbitDesk.ico" "/resource:$src\brand\OrbitDesk.ico,Orbit.Brand" /r:System.Security.dll /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$dist\Microsoft.Web.WebView2.Core.dll" "/r:$dist\Microsoft.Web.WebView2.WinForms.dll" "$dist\DesktopDialogs.cs" "$src\Night.cs" "$src\OrbitFolders.cs" "$src\VoicePulse.cs" "$src\UploadPipe.cs" "$src\BandVault.cs" "$src\BandShare.cs" "$src\ConfirmBandShare.cs" "$src\OwnerWindow.cs" "/r:$dist\zxing.dll" "$src\PanelSignal.cs" "$src\PhoneKit.cs" "$src\SpeakerFlow.cs" "$src\WindowsSpeaker.cs" "$src\NearbyProbe.cs" @winrt @extra
if($LASTEXITCODE -ne 0){throw 'Could not compile the native gallery'}
$start=[Diagnostics.ProcessStartInfo]::new("$dist\AcceptanceWindows.exe")
$start.WorkingDirectory=$dist
$start.UseShellExecute=$false
$start.CreateNoWindow=$true
$start.WindowStyle='Hidden'
$start.RedirectStandardOutput=$true
$start.RedirectStandardError=$true
foreach($key in 'LOCALAPPDATA','USERPROFILE','APPDATA','HOME','TMP','TEMP'){$start.EnvironmentVariables[$key]=$dist}
$p=[Diagnostics.Process]::Start($start)
try{
    if(!$p.WaitForExit(60000)){throw 'Timeout'}
    $p.StandardOutput.ReadToEnd()
    $p.StandardError.ReadToEnd()
    if($p.ExitCode -ne 0){throw 'Capture failed'}
    "ART=$dist\images"
}finally{$p.Dispose()}
