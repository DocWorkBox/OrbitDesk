// A console-only test. Simulated executables contain plain text; never run them.
using System;
using System.IO;
using System.Text;
using System.Security.Cryptography;
using System.Linq;

static class TestDesktopSwap {
    static string Hex(byte[] bytes){
        using(var h=SHA256.Create())return BitConverter.ToString(h.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
    }
    static string Write(string folder,string data){
        Directory.CreateDirectory(folder);
        string[] files={"OrbitDesk.exe","engine/OrbitWorker.exe","ui/index.html"};
        var manifest=new StringBuilder("OrbitDesk-Windows-x64\n");
        foreach(var rel in files){
            string f=Path.Combine(folder,rel);
            Directory.CreateDirectory(Path.GetDirectoryName(f));
            File.WriteAllText(f,data);
            manifest.Append(Hex(File.ReadAllBytes(f))+"  "+rel+"\n");
        }
        byte[] content=Encoding.UTF8.GetBytes(manifest.ToString());
        File.WriteAllBytes(Path.Combine(folder,"OrbitDesk.package"),content);
        return Hex(content);
    }
    static void Must(bool ok){if(!ok)throw new Exception("Bad swap or rollback");}
    public static int Main(){
        string scratch=Path.Combine(Path.GetTempPath(),"OrbitTest-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(scratch);
        string config=Path.Combine(scratch,"preferences.fixture");
        File.WriteAllText(config,"keep");
        foreach(string mode in new[]{"success","old_modified","foreign","bad_stage","wrong_pin","bad_start","fail_probe","cancel","backup_exists","locked"}){
            string root=Path.Combine(scratch,mode);
            string home=Path.Combine(root,"星眸桌搭 Portable");
            string next=Path.Combine(root,".orbit-next-"+Guid.NewGuid().ToString("N"));
            string backup=Path.Combine(root,"OrbitDesk.previous-test");
            string old=Write(home,"old"),fresh=Write(next,"new");
            if(mode=="foreign")File.WriteAllText(Path.Combine(home,"private.md"),"keep");
            if(mode=="old_modified")File.AppendAllText(Path.Combine(home,"ui/index.html"),"change");
            if(mode=="bad_stage")File.AppendAllText(Path.Combine(next,"ui/index.html"),"tamper");
            if(mode=="wrong_pin")fresh=old;
            if(mode=="backup_exists")Directory.CreateDirectory(backup);
            int started=0;
            bool success=false;
            using(var taken=mode=="locked"?File.Open(Path.Combine(home,"ui/index.html"),FileMode.Open,FileAccess.Read,FileShare.None):null){
                try{
                    OrbitInstaller.Exchange(home,next,backup,old,fresh,delegate(string dir){
                        Must(dir==home);
                        if(mode=="fail_probe")throw new IOException("unhealthy");
                        started++;
                        return mode!="bad_start";
                    },delegate{return mode!="cancel";});
                    success=true;
                }catch(IOException){}
            }
            Must(success==(mode=="success"));
            Must(File.ReadAllText(Path.Combine(home,"OrbitDesk.exe"))==(success?"new":"old"));
            if(mode=="foreign")Must(File.ReadAllText(Path.Combine(home,"private.md"))=="keep");
            if(success)Must(started==1 && File.ReadAllText(Path.Combine(backup,"OrbitDesk.exe"))=="old");
            if(mode=="bad_start")Must(started==1);
            if(!success && mode!="bad_start")Must(started==0);
            Must(File.ReadAllText(config)=="keep");
            Console.WriteLine("OK "+mode);
        }
        return 0;
    }
}
