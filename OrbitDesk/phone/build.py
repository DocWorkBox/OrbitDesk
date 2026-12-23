"""Build the optional personal Android relay using pinned, local dependencies."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import shutil
import ssl
import subprocess
import sys
import hashlib
import re
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
from toolchain import prepare, run, LAB, JDK, BASE, SRC, sha
sys.path.insert(0,str(BASE))
def relay_bundle():
    """The historical Android relay installs only its pinned v13 asset."""
    data=(Path(__file__).resolve().parents[1]/"band"/"assets"/"orbitpet-v13.rpk").read_bytes()
    if hashlib.sha256(data).hexdigest()!="50bfc87cb170b5f88a1b3e179ec32c89601ee23d3948927882232118264e2d52":
        raise ValueError("unexpected Android relay bundle")
    return data

KIT=Path("@aiot-toolkit/aiotpack/lib/compiler/javascript/vela/utils/signature/pem")
CERT="4e8e1ee24968b0dad6d0956a7e14d848b38b22a203f39c389a45d8737bdc4585"
PERMISSIONS={"BLUETOOTH","BLUETOOTH_CONNECT","FOREGROUND_SERVICE","FOREGROUND_SERVICE_CONNECTED_DEVICE","POST_NOTIFICATIONS"}


def lab_sign(folder,source,target):
    # Only use the same public SDK test identity as the local v8-v15 RPK.
    # No operator-provided path, release keystore or stored customer credential.
    sys.path.insert(0,str(SRC.parent/"band"/".deps"))
    from cryptography.hazmat.primitives import serialization as serial
    for modules in (SRC.parent/"watch"/"node_modules",BASE/"work"/"vela"/"node_modules"):
        if (modules/KIT/"certificate.pem").is_file():break
    cert=modules/KIT/"certificate.pem"
    if hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text("ascii"))).hexdigest()!=CERT:
        raise ValueError("Use the matching AIoT test toolkit")
    private=cert.with_name("private.pem")
    if private.is_symlink() or private.stat().st_size>16384:raise ValueError("Invalid SDK test identity")
    run("javac","--release","11","-encoding","utf8","-proc:none","-classpath",LAB/"apksig.jar",
        "-d",folder,SRC/"tools"/"LocalBuild.java")
    env=os.environ.copy()
    for key in ("JDK_JAVA_OPTIONS","JAVA_TOOL_OPTIONS","_JAVA_OPTIONS","CLASSPATH"):env.pop(key,None)
    env.update(TEMP=str(folder),TMP=str(folder))
    key=serial.load_pem_private_key(private.read_bytes(),password=None)
    subprocess.run([JDK/"bin"/"java.exe","-cp",str(folder)+";"+str(LAB/"apksig.jar"),"LocalBuild",
        source,target,cert,CERT],input=key.private_bytes(serial.Encoding.DER,serial.PrivateFormat.PKCS8,
        serial.NoEncryption()),env=env,cwd=folder,check=True,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)


def verify(apk):
    with ZipFile(apk) as z:
        names=set(z.namelist())
        if z.testzip() or not {"AndroidManifest.xml","classes.dex","resources.arsc"}<=names:
            raise ValueError("APK content")
        if len(names)!=len(z.namelist()) or z.read("assets/orbitpet-v13.rpk")!=relay_bundle():
            raise ValueError("Unexpected watch payload")
        if any(not re.fullmatch(r"AndroidManifest\.xml|classes\.dex|resources\.arsc|res/drawable(?:-v\d+)?/orbit\.xml|assets/orbitpet-v13\.rpk",name) for name in names):
            raise ValueError("Unexpected APK entries")
        data=z.read("classes.dex")
        for item in (b"Lcom/xiaomi/xms/wearable/Wearable;",b"Lcom/local/orbitpet/MainActivity;",
                     b"Lcom/local/orbitpet/HealthHandoff;",b"Lcom/local/orbitpet/RelayService;",
                     b"Lcom/local/orbitpet/WearBundle;",b"Lcom/local/orbitpet/Wire;"):
            if item not in data:raise ValueError("Missing application component")
    info=run(LAB/"aapt2.exe","dump","badging",apk,capture=True).stdout.decode("utf8","replace")
    if "package: name='com.local.orbitpet'" not in info or "launchable-activity: name='com.local.orbitpet.MainActivity'" not in info:
        raise ValueError("Incorrect Android application ID")
    if "versionCode='7'" not in info or "versionName='0.6.0'" not in info:
        raise ValueError("Wrong phone version")
    grants=set(re.findall(r"uses-permission(?:-sdk-\d+)?: name='android.permission.([A-Z_]+)'",info))
    if grants!=PERMISSIONS:raise ValueError("Unexpected permission list: "+str(sorted(grants)))
    print("package and permissions verified",sorted(grants))


def build(sign,check=False):
    prepare()
    with TemporaryDirectory(dir=LAB,prefix="app-") as runner:
        root=Path(runner)
        classes=root/"classes";classes.mkdir()
        bundle=root/"orbitpet-v13.rpk"
        bundle.write_bytes(relay_bundle())
        run("javac","--release","8","-encoding","utf8","-proc:none","-d",classes,
            SRC/"src"/"Wire.java",SRC/"src"/"Exchange.java",SRC/"src"/"WearBundle.java",
            SRC/"tests"/"WireTest.java",SRC/"tests"/"ExchangeTest.java",SRC/"tests"/"WearBundleTest.java",
            SRC/"src"/"HealthHandoff.java",SRC/"tests"/"HealthHandoffTest.java")
        for name in ["WireTest","ExchangeTest","HealthHandoffTest"]:
            run("java","-cp",classes,"com.local.orbitpet."+name)
        run("java","-cp",classes,"com.local.orbitpet.WearBundleTest",bundle)
        app=root/"app";app.mkdir()
        run("javac","-J-Duser.language=en","--release","8","-encoding","utf8","-g:none","-proc:none","-d",app,
            "-classpath",str(LAB/"android-all.jar")+";"+str(LAB/"wearable.jar"),*sorted((SRC/"src").glob("*.java")))
        run("jar","--create","--file",root/"client.jar","-C",app,".")
        dex=root/"dex";dex.mkdir()
        run("java","-Xmx880m","-cp","r8.jar","com.android.tools.r8.D8","--release","--min-api","28",
            "--lib",LAB/"android-all.jar","--output",dex,root/"client.jar",LAB/"wearable.jar")
        run(LAB/"aapt2.exe","compile","--dir",SRC/"res","-o",root/"res.zip")
        unsigned=root/"unsigned.apk"
        run(LAB/"aapt2.exe","link","-I",LAB/"android-all.jar","--manifest",SRC/"AndroidManifest.xml",
            "-o",unsigned,root/"res.zip")
        with ZipFile(unsigned,"a",ZIP_DEFLATED) as z:
            for name,payload in [("classes.dex",dex/"classes.dex"),("assets/orbitpet-v13.rpk",bundle)]:
                # Avoid embedding wall time, filesystem flags or the build directory.
                item=ZipInfo(name,(1980,1,1,0,0,0))
                item.create_system=0
                item.external_attr=0o100644<<16
                z.writestr(item,payload.read_bytes(),compress_type=ZIP_DEFLATED,compresslevel=6)
        verify(unsigned)
        if not sign:return
        signed=root/"verified.apk"
        lab_sign(root,unsigned,signed)
        verify(signed)
        out=BASE/"outputs"/"OrbitPhone-0.6.0-lab.apk"
        if check:
            if not out.is_file() or sha(out)!=sha(signed):raise ValueError("Rebuild differs from the local APK")
            print("Independent rebuild verified",sha(signed))
            return
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(signed,out)
        print(out.name,out.stat().st_size,sha(out))


if __name__=="__main__":
    if sys.argv[1:] not in ([],["--lab-apk"],["--verify-lab"]):raise SystemExit("usage: build.py [--lab-apk | --verify-lab]")
    build(len(sys.argv)>1,"--verify-lab" in sys.argv)
