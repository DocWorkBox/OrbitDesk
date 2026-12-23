$ErrorActionPreference="Stop"
$base=Split-Path (Split-Path $PSScriptRoot)
$hostSources=Join-Path $base "work\ptt"
$build=Join-Path $base "OrbitDesk\.build"
[void](New-Item -ItemType Directory -Path $build -Force)
$out=Join-Path $build "TestDockTarget.exe"
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /optimize+ /debug- /codepage:65001 /main:TestDockTarget "/out:$out" "$hostSources\DockTarget.cs" "$PSScriptRoot\TestDockTarget.cs"
if($LASTEXITCODE -ne 0){throw "Compile failed"}
$pin=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes("orbit-dock/v1/12345678-1234-5678-90ab-123456789abc")),0,16).Replace("-","").ToLowerInvariant()
$cases=@(
    @("NONE","","",""),@("NO_FLAG","","01AF",$pin),
    @("NO_SUFFIX","1","",$pin),@("NO_PIN","1","01AF",""),
    @("NO_HEX","1","01AG",$pin),@("LOWER","1","01af",$pin),
    @("INVALID_PIN","1","01AF",("z"*32)),@("SHORT","1","01AF",$pin.Substring(1)),
    @("BAD_FLAG","0","01AF",$pin),@("DIFFERENT","1","01AF",("0"*32)),
    @("MATCH","1","01AF",$pin)
)
$prev=@($env:ORBIT_PACKAGED,$env:ORBIT_DOCK_SUFFIX,$env:ORBIT_DOCK_PIN)
try {
    foreach($row in $cases){
        $env:ORBIT_PACKAGED=$row[1]
        $env:ORBIT_DOCK_SUFFIX=$row[2]
        $env:ORBIT_DOCK_PIN=$row[3]
        & $out $row[0]
        if($LASTEXITCODE -ne 0){throw "target $($row[0]): $LASTEXITCODE"}
    }
    "PASS "+$cases.Count+" selected dock cases, VT_CLSID and VT_LPWSTR, unknown types and null"
} finally {
    $env:ORBIT_PACKAGED=$prev[0]
    $env:ORBIT_DOCK_SUFFIX=$prev[1]
    $env:ORBIT_DOCK_PIN=$prev[2]
}
