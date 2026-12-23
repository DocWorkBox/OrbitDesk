param([string]$Destination)
# Regenerate the optional community shells. No changes to packaged assets unless
# the caller explicitly passes the ui directory.
$ErrorActionPreference='Stop'
$vsroot=Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\2022'
$kit=Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10'
$vc=Get-ChildItem -Path "$vsroot\*\VC\Tools\MSVC\*" -Directory | Where-Object {Test-Path -LiteralPath "$($_.FullName)\bin\Hostx64\x64\cl.exe"} | Sort-Object Name -Descending | Select-Object -First 1
$sdk=Get-ChildItem -LiteralPath "$kit\Include" -Directory | Where-Object { Test-Path -LiteralPath "$kit\Lib\$($_.Name)\um\x64\windowscodecs.lib" } | Sort-Object Name -Descending | Select-Object -First 1
if(!$vc -or !$sdk){ throw 'Visual Studio 2022 C++ x64 and Windows SDK required.' }
$build=Join-Path (Split-Path -Parent $PSScriptRoot) '.build\model'
[void][IO.Directory]::CreateDirectory($build)
if(!$Destination){$Destination=$build}
$folder=[IO.Directory]::CreateDirectory([IO.Path]::GetFullPath($Destination)).FullName
$tool="$($vc.FullName)\bin\Hostx64\x64"
$inc="$kit\Include\$($sdk.Name)"
$lib="$kit\Lib\$($sdk.Name)"
$source=Join-Path $PSScriptRoot 'studio.cpp'
$program=Join-Path $build 'Studio.exe'
$arguments=@('/nologo','/W4','/O2','/fp:precise','/MT','/EHsc','/utf-8','/std:c++17',"/I$($vc.FullName)\include","/I$inc\um","/I$inc\shared","/I$inc\winrt","/I$inc\ucrt","/Fo$build\studio.obj","/Fe$program",$source,'/link',"/LIBPATH:$($vc.FullName)\lib\x64","/LIBPATH:$lib\um\x64","/LIBPATH:$lib\ucrt\x64",'ole32.lib','windowscodecs.lib','kernel32.lib')
& "$tool\cl.exe" @arguments
if($LASTEXITCODE -ne 0){throw 'Studio compile failed'}
& $program "$folder\flash-yellow.png" "$folder\space-silver.png"
if($LASTEXITCODE -ne 0){throw 'Enclosure render failed'}
Get-FileHash -LiteralPath "$folder\flash-yellow.png","$folder\space-silver.png" | Format-Table -AutoSize
