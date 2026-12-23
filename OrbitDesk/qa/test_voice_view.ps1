param([switch]$Small)
$ErrorActionPreference='Stop'
$desk=Split-Path -Parent $PSScriptRoot
$lab=Join-Path $desk ('.build\voice-view-'+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory((Join-Path $lab 'ui'))
$pkg=Join-Path $env:USERPROFILE '.nuget\packages\microsoft.web.webview2\1.0.3719.77'
foreach($item in 'lib\net462\Microsoft.Web.WebView2.Core.dll','lib\net462\Microsoft.Web.WebView2.WinForms.dll','runtimes\win-x64\native\WebView2Loader.dll'){
    Copy-Item -LiteralPath (Join-Path $pkg $item) -Destination $lab
}
foreach($item in 'index.html','app.js','app.css','icons.svg','flash-yellow.png','space-silver.png'){
    Copy-Item -LiteralPath (Join-Path (Join-Path $desk 'ui') $item) -Destination (Join-Path $lab 'ui')
}
foreach($dir in 'frames','theme1','theme2'){
    Copy-Item -LiteralPath "$desk\watch\src\common\$dir" -Destination "$lab\ui" -Recurse
}
$exe=Join-Path $lab 'TestVoiceView.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- "/out:$exe" /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll "/r:$lab\Microsoft.Web.WebView2.Core.dll" "/r:$lab\Microsoft.Web.WebView2.WinForms.dll" "$desk\VoicePulse.cs" "$PSScriptRoot\TestVoiceView.cs"
if($LASTEXITCODE -ne 0){throw 'Unable to compile the offline WebView2 voice test'}
$opt=if($Small){'small'}else{'normal'}
Write-Output $lab
$log=Join-Path $lab 'result.txt'
$p=Start-Process -FilePath $exe -WorkingDirectory $lab -ArgumentList $opt -WindowStyle Hidden -Wait -PassThru -RedirectStandardOutput $log -RedirectStandardError (Join-Path $lab 'errors.txt')
Get-Content -LiteralPath $log
if($p.ExitCode -ne 0){throw ('Offline WebView2 voice test failed '+$p.ExitCode)}
