# For the normal build retain the .NET Framework compiler. For reproducible
# releases use a pinned Roslyn from a standard system .NET SDK installation.
$orbitCompiler="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$orbitCompilerArgs=@()
if($env:ORBIT_REPRO_BUILD -eq '1'){
    $orbitFw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
    $orbitCompiler=Join-Path $env:ProgramFiles 'dotnet\dotnet.exe'
    $orbitRoslyn=Join-Path $env:ProgramFiles 'dotnet\sdk\8.0.420\Roslyn\bincore\csc.dll'
    if(!(Test-Path -LiteralPath $orbitCompiler -PathType Leaf) -or !(Test-Path -LiteralPath $orbitRoslyn -PathType Leaf)){
        throw 'For --reproducible use x64 .NET SDK 8.0.420'
    }
    if((Get-FileHash -LiteralPath $orbitRoslyn -Algorithm SHA256).Hash -ne '06FB471D3451F082CF3DDE175163B177DF7A8E87F6518997B8FAF489FC95E98B'){
        throw 'Unexpected Roslyn compiler for the reproducible profile'
    }
    $orbitRepo=[IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
    if($orbitRepo.Contains(',') -or $orbitRepo.Contains('=')){throw 'Use a simple build directory'}
    $orbitCompilerArgs=@('exec',$orbitRoslyn,'/noconfig','/nostdlib+','/deterministic+','/langversion:7.3',
        "/pathmap:$orbitRepo=/_/src","/lib:$orbitFw","/r:$orbitFw\mscorlib.dll","/r:$orbitFw\System.dll",
        "/r:$orbitFw\System.Core.dll","/r:$orbitFw\System.Xml.dll","/r:$orbitFw\System.Data.dll",
        "/r:$orbitFw\System.Runtime.Serialization.dll","/r:$orbitFw\Microsoft.CSharp.dll")
}
