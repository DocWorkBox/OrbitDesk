param([switch]$EngineOnly,[switch]$ReuseEngine,[switch]$WithPhone)
$ErrorActionPreference="Stop"
$base=Split-Path $PSScriptRoot
$ptt=Join-Path $base 'work\ptt'
$dist=Join-Path $base 'outputs\OrbitDesk-1.0.2-win64'
$build=Join-Path $PSScriptRoot '.build'
$oldTmp=$env:TMP
$oldTemp=$env:TEMP
$oldPath=$env:PYTHONPATH
$oldPy=$env:PYINSTALLER_CONFIG_DIR
Push-Location -LiteralPath $base
try {
    foreach($d in $build,$dist,"$dist\ui"){
        [void](New-Item -ItemType Directory -Path $d -Force)
    }
    $env:TMP=$build
    $env:TEMP=$build
    $env:PYINSTALLER_CONFIG_DIR=$build
    $env:PYTHONPATH="$base;$PSScriptRoot\band\.deps"
    if(!$ReuseEngine){
        $opts=@('--noconfirm','--onedir','--console','--noupx','--log-level=WARN','--name','OrbitWorker','--icon',"$PSScriptRoot\brand\OrbitDesk.ico",
            '--distpath',"$build\dist",'--workpath',"$build\work",'--specpath',$build,'--version-file',"$PSScriptRoot\Worker.version",
            '--paths',$base,'--paths',"$PSScriptRoot\band\.deps",
            '--collect-binaries','sherpa_onnx','--hidden-import','_cffi_backend',
            '--exclude-module','ptt','--exclude-module','mimi_call','--exclude-module','mimi_local',
            '--exclude-module','mimi_web','--exclude-module','mimi_kws','--exclude-module','mimi_station',
            '--exclude-module','torch','--exclude-module','tensorflow','--exclude-module','scipy',
            '--exclude-module','IPython','--exclude-module','matplotlib','--exclude-module','transformers',
            '--exclude-module','onnxruntime','--exclude-module','PIL','--exclude-module','tkinter',
            '--exclude-module','pandas','--exclude-module','pytest','--exclude-module','sklearn',
            '--exclude-module','faster_whisper','--exclude-module','ctranslate2','--exclude-module','huggingface_hub',
            '--exclude-module','pydantic','--exclude-module','av','--exclude-module','tokenizers',
            '--exclude-module','sounddevice','--exclude-module','webrtcvad')
        if(!$WithPhone){$opts+=@('--exclude-module','OrbitDesk.phone')}
        foreach($sub in 'builtins','PROMPT.md','preview.html'){
            $to=if($sub -eq 'builtins'){'OrbitDesk\faces\builtins'}else{'OrbitDesk\faces'}
            $opts+=@('--add-data',"$PSScriptRoot\faces\$sub;$to")
        }
        $opts+=@('--add-data',"$PSScriptRoot\band\assets\OrbitPet-V1.rpk;OrbitDesk\band\assets")
        foreach($f in (Get-ChildItem -LiteralPath "$ptt\kws-model" -File | Where-Object {$_.Extension -eq '.onnx' -or $_.Name -in @('tokens.txt','hanzi.json','base.txt','pypinyin-LICENSE.txt','legacy-keywords.txt','hello-xiaomi.txt','xiaomi-hello.txt','LICENSE')})){
            $opts+=@('--add-data',"$($f.FullName);kws-model")
        }
        foreach($item in 'encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx','decoder-epoch-13-avg-2-chunk-16-left-64.onnx','joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx','tokens.txt','phones.txt','CMU-LICENSE.txt','VERIFY.md'){
            $opts+=@('--add-data',"$ptt\kws-bilingual\$item;kws-bilingual")
        }
        $opts+="$PSScriptRoot\worker.py"
        $ErrorActionPreference="Continue"
        & python -B -m PyInstaller @opts *> "$build\freeze.log"
        $ErrorActionPreference="Stop"
        if ($LASTEXITCODE -ne 0) {Get-Content "$build\freeze.log" -Tail 14;throw 'Freeze failed'}
        [void](New-Item -Path "$dist\engine" -ItemType Directory -Force)
        Copy-Item -Path "$build\dist\OrbitWorker\*" -Destination "$dist\engine" -Force -Recurse
    }
    $runtime="$dist\engine\_internal"
    foreach($exe in 'DotCallActivity','DockKeys','DockWakeInput','DockReconnect'){
        Copy-Item -LiteralPath "$ptt\$exe.exe" -Destination $runtime -Force
    }
    [void](New-Item -ItemType Directory -Force -Path "$runtime\webdot")
    foreach($f in 'DotSetup.exe','DotVoice.exe','WebMeter.exe','dock.js','identity.js','dot-session.js','WebView2Loader.dll','Microsoft.Web.WebView2.Core.dll','Microsoft.Web.WebView2.WinForms.dll'){
        Copy-Item -LiteralPath "$ptt\webdot\$f" -Destination "$runtime\webdot" -Force
        if($f.EndsWith(".dll")){Copy-Item -LiteralPath "$ptt\webdot\$f" -Destination $dist -Force}
    }
    if($EngineOnly){return}
    Copy-Item -LiteralPath "$PSScriptRoot\brand\orbit-128.png" -Destination "$dist\ui" -Force
    foreach($file in 'index.html','app.css','app.js','studio.js','icons.svg','flash-yellow.png','space-silver.png'){
        Copy-Item -LiteralPath "$PSScriptRoot\ui\$file" -Destination "$dist\ui" -Force
    }
    [void](New-Item -Path "$dist\ui\three" -ItemType Directory -Force)
    foreach($file in 'three.core.min.js','three.module.min.js','GLTFLoader.js','BufferGeometryUtils.js','LICENSE.txt'){
        Copy-Item -LiteralPath "$PSScriptRoot\ui\three\$file" -Destination "$dist\ui\three" -Force
    }
    # The same 384 pinned PNGs are used in the RPK, the gallery and the hero.
    & python -I -B -X utf8 -c "from pathlib import Path; import sys; sys.path.insert(0,str(Path.cwd())); from OrbitDesk.faces.make_stock import export; export(Path(sys.argv[1]))" "$dist\ui"
    if($LASTEXITCODE -ne 0){throw 'Stock gallery export failed'}
    $phone=Join-Path $base 'outputs\OrbitPhone-0.6.0-lab.apk'
    $optional=@()
    if($WithPhone){
        if(!(Test-Path -LiteralPath $phone -PathType Leaf)){throw 'Optional kit is missing'}
        if((Get-FileHash -LiteralPath $phone -Algorithm SHA256).Hash -ne 'A6D551E427F36EB591DB26417F44383329D7005E41E32E9982BE4CEAEDC26746'){
            throw 'The optional phone package does not match the approved test build. Check the signing record before updating the pin.'
        }
        $optional=@("/resource:$phone,Orbit.Phone.Lab")
    }
    $fw="$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
    $meta="C:\Program Files (x86)\Windows Kits\10\UnionMetadata\10.0.26100.0\Windows.winmd"
    & "$PSScriptRoot\prepare_qr.ps1" -Destination $dist
    $winrt=@("/r:$meta","/r:$fw\System.Runtime.dll","/r:$fw\System.Runtime.InteropServices.WindowsRuntime.dll","/r:$fw\System.Runtime.WindowsRuntime.dll","/r:$fw\System.Threading.Tasks.dll")
    . "$PSScriptRoot\compiler.ps1"
    & $orbitCompiler @orbitCompilerArgs /nologo /platform:x64 /target:exe /codepage:65001 /optimize+ /debug- "/out:$build\OrbitUpdate.exe" /r:System.Windows.Forms.dll "$PSScriptRoot\Deployment.cs" "$PSScriptRoot\UpdateSwap.cs"
    if($LASTEXITCODE -ne 0){throw 'Update worker failed to compile'}
    & $orbitCompiler @orbitCompilerArgs /nologo "/resource:$build\OrbitUpdate.exe,Orbit.Update" "/resource:$PSScriptRoot\.build\type\MiSans-Regular.ttf,Orbit.MiSans" "/resource:$PSScriptRoot\.build\type\MiSansVF.ttf,Orbit.MiSansVF" "/resource:$PSScriptRoot\model3d\OrbitDesk.glb,Orbit.Model" /platform:x64 /target:winexe /codepage:65001 /optimize+ /debug- "/out:$dist\OrbitDesk.exe" "/win32icon:$PSScriptRoot\brand\OrbitDesk.ico" "/resource:$PSScriptRoot\brand\OrbitDesk.ico,Orbit.Brand" /r:System.Security.dll /r:System.Web.Extensions.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll "/r:$dist\Microsoft.Web.WebView2.Core.dll" "/r:$dist\Microsoft.Web.WebView2.WinForms.dll" "$PSScriptRoot\Desk.cs" "$PSScriptRoot\DesktopUpdate.cs" "$PSScriptRoot\Deployment.cs" "$PSScriptRoot\Night.cs" "$PSScriptRoot\OrbitFolders.cs" "$PSScriptRoot\VoicePulse.cs" "$PSScriptRoot\UploadPipe.cs" "$PSScriptRoot\BandVault.cs" "$PSScriptRoot\BandShare.cs" "$PSScriptRoot\ConfirmBandShare.cs" "$PSScriptRoot\OwnerWindow.cs" "/r:$dist\zxing.dll" "$PSScriptRoot\PanelSignal.cs" "$PSScriptRoot\PhoneKit.cs" "$PSScriptRoot\SpeakerFlow.cs" "$PSScriptRoot\WindowsSpeaker.cs" "$PSScriptRoot\NearbyProbe.cs" @winrt @optional
    if($LASTEXITCODE -ne 0){throw 'Desk failed to compile'}
    $p=Start-Process -FilePath "$dist\OrbitDesk.exe" -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru -RedirectStandardError (Join-Path $build 'desk-selftest.err')
    if($p.ExitCode -ne 0){throw "Desk and engine smoke test failed $($p.ExitCode)"}
    'OK OrbitDesk'
} finally {
    $env:TMP=$oldTmp
    $env:TEMP=$oldTemp
    $env:PYTHONPATH=$oldPath
    $env:PYINSTALLER_CONFIG_DIR=$oldPy
    Pop-Location
}
