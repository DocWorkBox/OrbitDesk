$ErrorActionPreference='Stop'
$base=Split-Path $PSScriptRoot
$oldTemp=$env:TEMP
$oldTmp=$env:TMP
$env:TEMP=Join-Path $PSScriptRoot '.build'
$env:TMP=$env:TEMP
Push-Location -LiteralPath $base
try{
    & python -B .\OrbitDesk\pack.py
    if($LASTEXITCODE -ne 0){throw 'payload build failed'}
    $installer=Join-Path $base 'outputs\OrbitDesk-Setup-1.0.2-x64.exe'
    . "$PSScriptRoot\compiler.ps1"
    & $orbitCompiler @orbitCompilerArgs /nologo /define:ORBIT_INSTALLER "/resource:$PSScriptRoot\.build\type\MiSans-Regular.ttf,Orbit.MiSans" "/resource:$PSScriptRoot\ui\flash-yellow.png,Orbit.Shell" "/resource:$PSScriptRoot\.build\type\idle.png,Orbit.Face.idle" "/resource:$PSScriptRoot\.build\type\thinking.png,Orbit.Face.thinking" "/resource:$PSScriptRoot\.build\type\working.png,Orbit.Face.working" "/resource:$PSScriptRoot\.build\type\done.png,Orbit.Face.done" "/resource:$PSScriptRoot\.build\type\interrupted.png,Orbit.Face.interrupted" /platform:x64 /target:winexe /codepage:65001 /optimize+ /debug- "/out:$installer" "/win32icon:$PSScriptRoot\brand\OrbitDesk.ico" "/resource:$PSScriptRoot\brand\OrbitDesk.ico,Orbit.Brand" /r:Microsoft.CSharp.dll /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /resource:outputs\OrbitDesk-1.0.2-win64.zip,Orbit.Payload .\OrbitDesk\Setup.cs .\OrbitDesk\Deployment.cs .\OrbitDesk\OrbitFolders.cs .\OrbitDesk\Night.cs
    if($LASTEXITCODE -ne 0){throw 'installer compilation failed'}
    $p=Start-Process -FilePath $installer -ArgumentList '--verify-only' -WindowStyle Hidden -Wait -PassThru -RedirectStandardError (Join-Path $env:TEMP 'installer-selftest.err')
    if($p.ExitCode -ne 0){throw "installer verification failed $($p.ExitCode)"}
    Get-FileHash -LiteralPath $installer | Select-Object -ExpandProperty Hash
}finally{
    Pop-Location
    $env:TMP=$oldTmp
    $env:TEMP=$oldTemp
}
