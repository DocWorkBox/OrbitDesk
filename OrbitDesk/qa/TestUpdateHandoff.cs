// Compile this console test into its own temporary directory. It uses the real
// helper embedded in a locally built OrbitDesk.exe and two inert stand-ins.
// Neither stand-in starts a WebView, a service, or accesses any device.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

static class TestUpdateHandoff {
    static string Hex(string path){
        using(var stream=File.OpenRead(path))
        using(var hash=SHA256.Create())
            return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }
    static void Check(bool ok,string reason){if(!ok)throw new IOException(reason);}
    static string PathOf(string root,string name){return Path.Combine(root,name);}
    static string Package(string root,string label){
        Directory.CreateDirectory(root);
        Directory.CreateDirectory(PathOf(root,"engine"));
        Directory.CreateDirectory(PathOf(root,"ui"));
        File.Copy(Assembly.GetExecutingAssembly().Location,PathOf(root,"OrbitDesk.exe"));
        File.Copy(Assembly.GetExecutingAssembly().Location,PathOf(root,@"engine\OrbitWorker.exe"));
        File.WriteAllText(PathOf(root,@"ui\index.html"),label);
        var rows=new StringBuilder("OrbitDesk-Windows-x64\n");
        foreach(string name in new[]{"OrbitDesk.exe","engine/OrbitWorker.exe","ui/index.html"})
            rows.Append(Hex(PathOf(root,name))+"  "+name+"\n");
        string marker=PathOf(root,"OrbitDesk.package");
        File.WriteAllBytes(marker,Encoding.UTF8.GetBytes(rows.ToString()));
        return Hex(marker);
    }
    static int Parent(string mode,string root,string id,string before,string after){
        string agent=PathOf(root,"OrbitDesk.Update."+id+".exe");
        var start=new ProcessStartInfo(agent){
            WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true
        };
        using(var helper=Process.Start(start))
        using(var self=Process.GetCurrentProcess()){
            helper.StandardInput.WriteLine(self.Id+"|"+self.StartTime.ToUniversalTime().Ticks+"|"+id+"|"+before+"|"+after);
            helper.StandardInput.Flush();
            var line=helper.StandardOutput.ReadLineAsync();
            Check(line.Wait(20000) && line.Result=="READY","preflight");
            if(mode=="abort"){
                helper.StandardInput.Close();
                Check(helper.WaitForExit(5000) && helper.ExitCode!=0,"expected aborted handoff");
            }else{
                helper.StandardInput.WriteLine(mode=="resume"?"RESUME":"APPLY");
                helper.StandardInput.Flush();
            }
        }
        return 0;
    }
    static void Scenario(Assembly product,string mode){
        string id=Guid.NewGuid().ToString("N");
        string root=PathOf(Path.GetTempPath(),"Orbit-Handoff-"+id);
        Directory.CreateDirectory(root);
        string live=PathOf(root,"星眸桌搭 Portable"),stage=PathOf(root,".orbit-next-"+id);
        string before=Package(live,"old"),after=Package(stage,"new");
        string agent=PathOf(root,"OrbitDesk.Update."+id+".exe");
        using(var raw=product.GetManifestResourceStream("Orbit.Update"))
        using(var file=new FileStream(agent,FileMode.CreateNew,FileAccess.Write))raw.CopyTo(file);
        var cmd=new ProcessStartInfo(PathOf(live,"OrbitDesk.exe"),
            String.Join(" ",new[]{"--parent",mode,id,before,after})){
            WorkingDirectory=live,UseShellExecute=false,CreateNoWindow=true
        };
        using(var parent=Process.Start(cmd))
            Check(parent.WaitForExit(30000) && parent.ExitCode==0,"parent did not exit cleanly");
        if(mode=="abort"){
            Check(Hex(PathOf(live,"OrbitDesk.package"))==before && Directory.Exists(stage),"cancel changed the old app");
            Check(!File.Exists(PathOf(root,"opened")),"cancel relaunched the app");
        }else{
            bool resume=mode=="resume";
            for(int i=0;i<140 && (!File.Exists(PathOf(root,"opened")) ||
                (resume && !File.Exists(PathOf(root,"resumed"))));i++)Thread.Sleep(100);
            Check(File.Exists(PathOf(root,"opened")),"new app never received the ready event");
            Check(File.Exists(PathOf(root,"resumed"))==resume,"voice restore mismatch");
            Check(!Directory.Exists(stage) && Hex(PathOf(live,"OrbitDesk.package"))==after,"wrong active version");
            string backup=Directory.GetDirectories(root,"OrbitDesk.previous-*").Single();
            Check(Hex(PathOf(backup,"OrbitDesk.package"))==before,"wrong backup");
        }
        Console.WriteLine("OK real embedded helper / "+mode);
    }
    public static int Main(string[] args){
        try{
            string here=Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            string root=Path.GetDirectoryName(here);
            if(args.Length==5 && args[0]=="--parent")return Parent(args[1],root,args[2],args[3],args[4]);
            if(args.Length==1 && args[0]=="--self-test")return File.ReadAllText(PathOf(here,@"ui\index.html"))=="new"?0:8;
            if(args.Length==1 && args[0]=="--restore-standby"){
                File.WriteAllText(PathOf(Path.GetDirectoryName(root),"resumed"),"yes");return 0;
            }
            if(args.Length==1 && args[0]=="--overview"){
                var token=Environment.GetEnvironmentVariable("ORBIT_UPDATE_READY");
                Check(Path.GetFileName(root)=="Orbit-Handoff-"+token,"wrong transaction");
                using(var signal=EventWaitHandle.OpenExisting(@"Local\OrbitDesk.Updated."+token)){
                    Check(signal.Set(),"no ready signal");
                    File.WriteAllText(PathOf(root,"opened"),"yes");Thread.Sleep(650);
                }
                return 0;
            }
            if(args.Length!=2 || args[0]!="--test-build")return 2;
            var product=Assembly.ReflectionOnlyLoad(File.ReadAllBytes(args[1]));
            foreach(var mode in new[]{"abort","apply","resume"})Scenario(product,mode);
            return 0;
        }catch(Exception e){Console.Error.WriteLine(e.ToString());return 1;}
    }
}
