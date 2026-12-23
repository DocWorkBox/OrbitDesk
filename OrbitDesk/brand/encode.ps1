$ErrorActionPreference='Stop'
if(!('OrbitIconWriter' -as [type])){
    Add-Type -Path "$PSScriptRoot\OrbitIconWriter.cs" -ReferencedAssemblies System.Drawing,System.Core
}
[OrbitIconWriter]::Write($PSScriptRoot)
Get-FileHash -LiteralPath "$PSScriptRoot\OrbitDesk.ico","$PSScriptRoot\orbit-128.png" | Format-Table -AutoSize
