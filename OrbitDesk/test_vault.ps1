$ErrorActionPreference="Stop"
$folder=Join-Path $PSScriptRoot '.build'
[void](New-Item -ItemType Directory -Path $folder -Force)
if(-not (Test-Path -LiteralPath "$PSScriptRoot\BandVault.cs")){throw "No native authorization vault yet"}
$bin=Join-Path $folder 'TestVault.exe'
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /debug- /optimize+ /codepage:65001 /r:System.Security.dll "/out:$bin" "$PSScriptRoot\BandVault.cs" "$PSScriptRoot\TestVault.cs"
if($LASTEXITCODE -ne 0){throw 'Vault did not compile'}
& $bin
if($LASTEXITCODE -ne 0){throw 'Vault checks failed'}
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    & python -B -X utf8 -m OrbitDesk.qa.vault_fixture
    if($LASTEXITCODE -ne 0){throw 'Cross-language synthetic vault check failed'}
} finally { Pop-Location }
