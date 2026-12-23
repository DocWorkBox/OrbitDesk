using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.IO.Compression;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;

// This harness uses only copies in a new directory. Do not call Main or
// Shortcut on an installer from the test, or read the Windows user profile.
class TestUpgrade {
    [System.Runtime.InteropServices.DllImport("kernel32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode,SetLastError=true)]
    static extern Microsoft.Win32.SafeHandles.SafeFileHandle CreateFile(string name,uint access,uint share,
        IntPtr attributes,uint mode,uint flags,IntPtr template);
    static void TemporaryLock(string home,string target,string prior){
        var parked=Path.Combine(home,"temporary-rename");
        // Hold only the project's disposable fixture. Exclude FILE_SHARE_DELETE
        // so the first rename must fail, then release the lock from another thread.
        using(var hold=CreateFile(target,1,3,IntPtr.Zero,3,0x02000000,IntPtr.Zero)){
            Assert(!hold.IsInvalid,"test directory handle");
            bool blocked=false;
            try{Directory.Move(target,parked);}
            catch(UnauthorizedAccessException){blocked=true;}
            catch(IOException){blocked=true;}
            Assert(blocked && Directory.Exists(target) && !Directory.Exists(parked),"fixture transiently locked");
            var release=new System.Threading.Thread(()=>{System.Threading.Thread.Sleep(160);hold.Dispose();});
            release.Start();
            try{Call("MoveDeployment",target,parked);}finally{release.Join();}
        }
        Call("MoveDeployment",parked,target);
        Assert(Digest(Path.Combine(target,"OrbitDesk.package"))==prior,"transient rename recovered without overwrite");
    }
    static string Digest(string path) {
        using(var f=File.OpenRead(path))using(var h=SHA256.Create())
            return BitConverter.ToString(h.ComputeHash(f)).Replace("-","").ToLowerInvariant();
    }
    static Type installer;
    static object Call(string name,params object[] args) {
        try {return installer.GetMethod(name,BindingFlags.NonPublic|BindingFlags.Static).Invoke(null,args);}
        catch(TargetInvocationException e){throw e.InnerException;}
    }
    static void Assert(bool ok,string label){
        if(!ok)throw new Exception(label);
        Console.WriteLine("OK "+label);
    }
    static string Build(string path){
        return FileVersionInfo.GetVersionInfo(Path.Combine(path,"OrbitDesk.exe")).ProductVersion;
    }
    static void Main(string[] args){
        if(args.Length!=2)throw new Exception("Pass the installer and an earlier local portable ZIP.");
        var parent=Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
        var home=Path.Combine(parent,"fixture-"+Guid.NewGuid().ToString("N").Substring(0,8));
        if(Directory.Exists(home))throw new Exception("EXPECTED_NEW_FOLDER");
        Directory.CreateDirectory(home);
        var target=Path.Combine(home,"OrbitDesk");
        var setup=Path.GetFullPath(args[0]);
        installer=Assembly.LoadFile(setup).GetType("OrbitInstaller",true);
        var current=FileVersionInfo.GetVersionInfo(setup).ProductVersion;
        ZipFile.ExtractToDirectory(args[1],target,Encoding.UTF8);
        var original=Build(target);
        Console.WriteLine("UPGRADE "+Path.GetFileName(args[1])+" to "+current);
        Call("CheckDeployment",target);
        var old=Digest(Path.Combine(target,"OrbitDesk.package"));
        TemporaryLock(home,target,old);
        var local=Path.Combine(home,"Local","OrbitDesk");
        Directory.CreateDirectory(local);
        Environment.SetEnvironmentVariable("LOCALAPPDATA",Path.GetDirectoryName(local));
        var pref=Path.Combine(local,"settings.json");
        File.WriteAllText(pref,"{\"test-sentinel\":true}");
        var canary=Digest(pref);
        var marker=Path.Combine(target,"unknown.txt");
        File.WriteAllText(marker,"user data");
        try {Call("Deploy",target,null);throw new Exception("unexpected update");}
        catch(IOException e){Assert(e.Message=="NOT_OURS" && File.ReadAllText(marker)=="user data","extra user file retained");}
        File.Delete(marker);
        bool noLeaks=true;
        for(int i=1;i<=3;i++){
            int phase=i;
            Action<int,int> interrupt=(step,value)=>{
                if(phase==step && (step!=1 || value>=15))throw new IOException("TEST_CANCEL");
            };
            try{Call("Deploy",target,interrupt);throw new Exception("did not interrupt");}
            catch(IOException e){Assert(e.Message=="TEST_CANCEL","simulated interruption during step "+i);}
            Call("CheckDeployment",target);
            Assert(old==Digest(Path.Combine(target,"OrbitDesk.package")),"previous version intact after step "+i);
            var leftovers=Directory.GetDirectories(home,".orbit-next-*");
            noLeaks&=leftovers.Length==0;
            Console.WriteLine("STALE "+leftovers.Length+" folders, "+leftovers.Sum(x=>Directory.GetFiles(x,"*",SearchOption.AllDirectories).Sum(y=>new FileInfo(y).Length))+" bytes");
        }
        string foreign=null;
        Action<int,int> addFile=(step,value)=>{
            if(step!=3)return;
            var next=Directory.GetDirectories(home,".orbit-next-*").Single();
            foreign=Path.Combine(next,"unrelated.txt");
            File.WriteAllText(foreign,"untouched");
        };
        if(noLeaks){
            try{Call("Deploy",target,addFile);throw new Exception("unexpected overwrite");}
            catch(IOException e){Assert(e.Message=="NOT_OURS" && File.ReadAllText(foreign)=="untouched","foreign file retained on abort");}
            Assert(Directory.GetFiles(Path.GetDirectoryName(foreign),"*",SearchOption.AllDirectories).Length==1,"only external file remains");
            File.Delete(foreign);
            Directory.Delete(Path.GetDirectoryName(foreign),false);
        }
        int last=0,stages=0;
        Action<int,int> meter=(phase,value)=>{
            if(value<last||value>100)throw new Exception("progress not monotone");
            last=value;stages|=1<<phase;
        };
        Call("Deploy",target,meter);
        Call("CheckDeployment",target);
        Assert(stages==14 && last>=97 && Build(target)==current,"upgraded and checked new install");
        var backup=Directory.GetDirectories(home,"OrbitDesk.previous-*").Single();
        Call("CheckDeployment",backup);
        Assert(Build(backup)==original && Digest(Path.Combine(backup,"OrbitDesk.package"))==old,"exact original backup");
        Assert(Digest(pref)==canary && Directory.GetFiles(local,"*",SearchOption.AllDirectories).Length==1,"isolated preferences unchanged");
        Assert(noLeaks,"interrupted upgrades leave no staged files");
    }
}
