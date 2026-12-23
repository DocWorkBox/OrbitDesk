$ErrorActionPreference='Stop'
$target=Join-Path $PSScriptRoot '..\.build\dot-lab'
if(!(Test-Path -LiteralPath (Join-Path $target 'WebView2Loader.dll'))){& "$PSScriptRoot\build.ps1"}
Push-Location -LiteralPath $target
try{
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- /out:AudioVisibility.exe /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:Microsoft.Web.WebView2.Core.dll /r:Microsoft.Web.WebView2.WinForms.dll "$PSScriptRoot\AudioVisibility.cs" "$PSScriptRoot\..\..\work\ptt\webdot\DotMediaGate.cs"
    if($LASTEXITCODE -ne 0){throw 'Visibility fixture compilation failed'}
    'OK AudioVisibility.exe'
}finally{Pop-Location}
