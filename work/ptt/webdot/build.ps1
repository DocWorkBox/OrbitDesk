param([ValidateSet("Setup","Voice")] [string]$Target="Setup",[switch]$Revision)
$ErrorActionPreference='Stop'
$pkg=Join-Path $env:USERPROFILE '.nuget\packages\microsoft.web.webview2\1.0.3719.77'
$oldtmp=$env:TMP
$oldtemp=$env:TEMP
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:TMP=$PSScriptRoot
    $env:TEMP=$PSScriptRoot
    foreach ($item in 'lib\net462\Microsoft.Web.WebView2.Core.dll','lib\net462\Microsoft.Web.WebView2.WinForms.dll','runtimes\win-x64\native\WebView2Loader.dll'){
        $dest=Join-Path $PSScriptRoot (Split-Path $item -Leaf)
        $source=Join-Path $pkg $item
        if (!(Test-Path -LiteralPath $dest) -or (Get-FileHash $dest).Hash -ne (Get-FileHash $source).Hash) {
            Copy-Item -LiteralPath $source -Destination $dest
        }
    }
    $out="Dot$Target.exe"
    if ($Revision){$out="Dot$($Target)3.exe"}
    $extra=@("BindingHeader.cs","BindingCheck.cs")
    if($Target -eq "Voice"){$extra=@("DotMediaGate.cs","CallPanel.cs","$PSScriptRoot\..\..\..\OrbitDesk\PanelSignal.cs")}
    . "$PSScriptRoot\..\..\..\OrbitDesk\compiler.ps1"
    & $orbitCompiler @orbitCompilerArgs /nologo "/define:ORBIT_$Target" "/resource:$PSScriptRoot\..\..\..\OrbitDesk\.build\type\MiSans-Regular.ttf,Orbit.MiSans" /platform:x64 /target:winexe /codepage:65001 /optimize+ /debug- "/out:$out" "/win32icon:$PSScriptRoot\..\..\..\OrbitDesk\brand\OrbitDesk.ico" "/resource:$PSScriptRoot\..\..\..\OrbitDesk\brand\OrbitDesk.ico,Orbit.Brand" /r:System.Security.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:Microsoft.Web.WebView2.Core.dll /r:Microsoft.Web.WebView2.WinForms.dll Shared.cs "$Target.cs" "$PSScriptRoot\..\..\..\OrbitDesk\OrbitFolders.cs" "$PSScriptRoot\..\..\..\OrbitDesk\Night.cs" "$PSScriptRoot\..\DockTarget.cs" @extra
    if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
    $p=Start-Process -FilePath (Join-Path $PSScriptRoot $out) -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru -RedirectStandardError (Join-Path $env:TEMP "Dot$Target-selftest.err")
    if ($p.ExitCode -ne 0) { throw "Self test failed $($p.ExitCode)" }
    "OK $out"
} finally {
    $env:TMP=$oldtmp
    $env:TEMP=$oldtemp
    Pop-Location
}
