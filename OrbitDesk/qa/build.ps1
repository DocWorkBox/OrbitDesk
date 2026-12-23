$ErrorActionPreference='Stop'
$repo=Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$hostSources=Join-Path $repo 'work\ptt\webdot'
$target=Join-Path $repo 'OrbitDesk\.build\dot-lab'
$pkg=Join-Path $env:USERPROFILE '.nuget\packages\microsoft.web.webview2\1.0.3719.77'
[void][IO.Directory]::CreateDirectory($target)
foreach($item in 'lib\net462\Microsoft.Web.WebView2.Core.dll','lib\net462\Microsoft.Web.WebView2.WinForms.dll','runtimes\win-x64\native\WebView2Loader.dll'){
    $dll=Join-Path $pkg $item
    Copy-Item -LiteralPath $dll -Destination $target
}
foreach($name in 'identity.js','dock.js','dot-session.js'){
    Copy-Item -LiteralPath (Join-Path $hostSources $name) -Destination $target
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'dot-fixture.js') -Destination $target
Push-Location -LiteralPath $target
try{
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- /out:DotLab.exe /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:Microsoft.Web.WebView2.Core.dll /r:Microsoft.Web.WebView2.WinForms.dll "$PSScriptRoot\DotLab.cs" "$hostSources\DotMediaGate.cs"
    if($LASTEXITCODE -ne 0){throw 'Lab build failed'}
    'OK DotLab.exe'
}finally{Pop-Location}
