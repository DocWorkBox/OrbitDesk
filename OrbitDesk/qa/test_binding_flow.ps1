$ErrorActionPreference='Stop'
$repo=Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$prod=Join-Path $repo 'work\ptt\webdot'
$target=Join-Path $repo 'OrbitDesk\.build\bind-qa'
$pkg=Join-Path $env:USERPROFILE '.nuget\packages\microsoft.web.webview2\1.0.3719.77'
[void][IO.Directory]::CreateDirectory($target)
foreach($item in 'lib\net462\Microsoft.Web.WebView2.Core.dll','lib\net462\Microsoft.Web.WebView2.WinForms.dll','runtimes\win-x64\native\WebView2Loader.dll'){
    Copy-Item -LiteralPath (Join-Path $pkg $item) -Destination $target
}
$script=[IO.File]::ReadAllText((Join-Path $prod 'identity.js'),[Text.Encoding]::UTF8)
$script=$script.Replace("'https://chatgpt.com'","'https://orbit-bind.invalid'")
if(!$script.Contains("'https://orbit-bind.invalid'") -or $script.Contains('chatgpt.com')){throw 'Unrecognized identity source'}
[IO.File]::WriteAllText((Join-Path $target 'identity.js'),$script,[Text.UTF8Encoding]::new($false))
Push-Location -LiteralPath $target
try {
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- /out:TestBindFlow.exe /main:TestBindFlow /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:Microsoft.Web.WebView2.Core.dll /r:Microsoft.Web.WebView2.WinForms.dll "$PSScriptRoot\TestBindFlow.cs" "$repo\OrbitDesk\OrbitFolders.cs" "$repo\OrbitDesk\Night.cs" "$prod\BindingHeader.cs" "$prod\Setup.cs" "$prod\BindingCheck.cs"
    if($LASTEXITCODE -ne 0){throw 'Bind fixture compilation failed'}
    if([IO.File]::ReadAllText((Join-Path $prod 'Setup.cs')).Contains('https://')){throw 'The fixture only permits its own in-memory document'}
    $guard=[IO.File]::ReadAllText((Join-Path $prod 'BindingCheck.cs'))
    if($guard.Contains('https://') -or $guard.Contains('.click(')){throw 'Only passive inspection allowed'}
    & .\TestBindFlow.exe
    if($LASTEXITCODE -ne 0){throw 'Bind fixture failed'}
} finally {Pop-Location}
