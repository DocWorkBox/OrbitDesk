param([Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference='Stop'
function Get-OrbitQrStreamDigest([System.IO.Stream]$Stream) {
    $hashAlgorithm=[System.Security.Cryptography.SHA256]::Create()
    try {return ([System.BitConverter]::ToString($hashAlgorithm.ComputeHash($Stream))).Replace('-','')}
    finally {$hashAlgorithm.Dispose()}
}
function Get-OrbitQrFileDigest([string]$Path) {
    $file=[System.IO.File]::OpenRead($Path)
    try {return (Get-OrbitQrStreamDigest $file)} finally {$file.Dispose()}
}
$name='zxing.net.0.16.11.nupkg'
$package=Join-Path $PSScriptRoot ".build\wheelhouse-312\$name"
if(!(Test-Path -LiteralPath $package -PathType Leaf)){
    $package=Join-Path $env:USERPROFILE ".nuget\packages\zxing.net\0.16.11\$name"
}
if(!(Test-Path -LiteralPath $package -PathType Leaf)){throw 'Missing ZXing.Net 0.16.11. Run python -m OrbitDesk.rebuild --prepare first.'}
if((Get-Item -LiteralPath $package).Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Package is a link'}
$dest=Get-Item -LiteralPath $Destination
if(!$dest.PSIsContainer -or ($dest.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Use a normal directory'}
$target=Join-Path $dest.FullName 'zxing.dll'
$hash='52f00a43f9574a411009899a6236f3efb5b597fbae0f3163dfec9cbb0c1f4d38'
if(Test-Path -LiteralPath $target){
    if(((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint) -or (Get-OrbitQrFileDigest $target) -ne $hash){throw 'Unrecognized ZXing DLL'}
    return
}
Add-Type -AssemblyName System.IO.Compression
$inputFile=[IO.File]::OpenRead($package)
try {
    if((Get-OrbitQrStreamDigest $inputFile) -ne '7d39234d668e558b3d374d18116ed57021d7c0df482801f1e1db4f1db9314ec3'){throw 'Unexpected ZXing package'}
    $inputFile.Position=0
    $pkg=[IO.Compression.ZipArchive]::new($inputFile,[IO.Compression.ZipArchiveMode]::Read,$true)
    try {
        $part=$pkg.GetEntry('lib/net48/zxing.dll')
        if(!$part -or $part.Length -ne 531968){throw 'Missing net48 image library'}
        $reader=$part.Open()
        try {
            $out=[IO.File]::Open($target,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
            try {$reader.CopyTo($out)} finally {$out.Dispose()}
        } finally {$reader.Dispose()}
    } finally {$pkg.Dispose()}
} finally {$inputFile.Dispose()}
if((Get-OrbitQrFileDigest $target) -ne $hash){throw 'Invalid ZXing DLL'}
