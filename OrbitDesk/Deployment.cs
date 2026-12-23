using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;

// The installer and the in-app updater enforce exactly the same ownership rules.
partial class OrbitInstaller {
    const string Marker="OrbitDesk.package";
    const string Family="OrbitDesk-Windows-x64";
    static string Hash(Stream s){using(var alg=SHA256.Create())return BitConverter.ToString(alg.ComputeHash(s)).Replace("-","").ToLowerInvariant();}
    static void Safe(string path){
        if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new IOException("REPARSE");
    }
    static void CheckDeployment(string home){
        Safe(home);
        string marker=Path.Combine(home,Marker);
        if(!File.Exists(marker) || new FileInfo(marker).Length>1048576)throw new IOException("NOT_OURS");
        Safe(marker);
        var rows=File.ReadAllLines(marker,Encoding.UTF8);
        if(rows.Length<4 || rows.Length>1800 || rows[0]!=Family)throw new IOException("NOT_OURS");
        var expected=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(var row in rows.Skip(1)){
            if(row.Length<67 || row.Substring(64,2)!="  ")throw new IOException("NOT_OURS");
            var rel=row.Substring(66);
            if(rel.Contains(":") || rel.Contains("\\") || rel.Split('/').Any(x=>String.IsNullOrEmpty(x) || x==".." || x=="." || x.TrimEnd(' ','.')!=x))
                throw new IOException("NOT_OURS");
            var path=Path.GetFullPath(Path.Combine(home,rel));
            if(!path.StartsWith(home+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)
                    || expected.ContainsKey(path))throw new IOException("NOT_OURS");
            expected.Add(path,row.Substring(0,64));
        }
        foreach(string p in new[]{"OrbitDesk.exe",@"engine\OrbitWorker.exe",@"ui\index.html"})
            if(!expected.ContainsKey(Path.Combine(home,p)))throw new IOException("NOT_OURS");
        var dirs=new Stack<string>();
        dirs.Push(home);
        long total=0;
        int visited=0;
        while(dirs.Count!=0){
            var here=dirs.Pop();
            if(++visited>1800)throw new IOException("NOT_OURS");
            foreach(var child in Directory.EnumerateFileSystemEntries(here)){
                Safe(child);
                if(Directory.Exists(child)){dirs.Push(child);continue;}
                if(child==marker)continue;
                string digest;
                if(!expected.TryGetValue(child,out digest))throw new IOException("NOT_OURS");
                using(var file=File.OpenRead(child)){
                    total+=file.Length;
                    if(total>340000000 || Hash(file)!=digest)throw new IOException("NOT_OURS");
                }
                expected.Remove(child);
            }
        }
        if(expected.Count!=0)throw new IOException("NOT_OURS");
    }
    static void CheckIdle(string target){
        if(InUse(target,0))throw new IOException("RUNNING");
    }
    internal static bool InUse(string target,int except){
        foreach(string n in new[]{"OrbitDesk","OrbitWorker","DotVoice","DotSetup","MimiVoice","MimiSetup","WebMeter","DockWakeInput","DockKeys","DockReconnect","DotCallActivity"})
            foreach(var p in Process.GetProcessesByName(n))using(p){
                if(p.Id==except)continue;
                string path=null;
                try{path=p.MainModule.FileName;}catch{}
                if(path!=null && path.StartsWith(target+"\\",StringComparison.OrdinalIgnoreCase))
                    return true;
            }
        return false;
    }
    // Security scanning may hold a freshly extracted file momentarily.
    // Retry just the rename. Recheck that the same two paths are still
    // eligible after each wait. Never remove or replace a new destination.
    static void MoveDeployment(string source,string destination){
        string parent=Path.GetDirectoryName(source);
        if(!String.Equals(parent,Path.GetDirectoryName(destination),StringComparison.OrdinalIgnoreCase))
            throw new IOException("NOT_OURS");
        for(int attempt=0;;attempt++){
            try{Directory.Move(source,destination);return;}
            catch(Exception e){
                int win=e.HResult & 0xffff;
                if(attempt>=4 || (!(e is UnauthorizedAccessException) && !(e is IOException))
                    || (win!=5 && win!=32 && win!=33))throw;
                System.Threading.Thread.Sleep(75<<attempt);
                Safe(parent);
                if(!Directory.Exists(source) || File.Exists(destination) || Directory.Exists(destination))throw;
                CheckIdle(source);
                CheckDeployment(source);
            }
        }
    }

    internal static void ConfirmTree(string dir,string expected){
        var root=new DirectoryInfo(dir);
        if(!root.Exists || root.Parent==null || !String.Equals(root.FullName,dir,StringComparison.OrdinalIgnoreCase))
            throw new IOException("NOT_OURS");
        for(var node=root;node!=null;node=node.Parent)Safe(node.FullName);
        CheckDeployment(dir);
        using(var file=File.OpenRead(Path.Combine(dir,Marker))){
            if(Hash(file)!=expected)throw new IOException("UPDATE_CHANGED");
        }
    }

    internal static void Discard(string folder,string pin){
        // Clean only our verified random staging tree. Never recurse over a
        // replaced path or delete an unrecognized file introduced by another app.
        if(!System.Text.RegularExpressions.Regex.IsMatch(Path.GetFileName(folder),@"\A\.orbit-next-[a-f0-9]{32}\z"))return;
        CheckIdle(folder);ConfirmTree(folder,pin);
        var dirs=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach(string row in File.ReadAllLines(Path.Combine(folder,Marker)).Skip(1)){
            string path=Path.GetFullPath(Path.Combine(folder,row.Substring(66)));
            for(var dir=Path.GetDirectoryName(path);dir!=folder;dir=Path.GetDirectoryName(dir)){
                Safe(dir);dirs.Add(dir);
            }
            Safe(folder);Safe(path);File.Delete(path);
        }
        File.Delete(Path.Combine(folder,Marker));
        foreach(string dir in dirs.OrderByDescending(x=>x.Length)){Safe(dir);Directory.Delete(dir,false);}
        Directory.Delete(folder,false);
    }

    // Paths must be siblings on the same volume. Only rename trees. Neither the
    // previous installation nor user-added data is deleted, including on errors.
    internal static void Exchange(string home,string next,string backup,string oldPin,string newPin,
                                  Func<string,bool> launch,Func<bool> ready){
        string parent=Path.GetDirectoryName(home);
        if(parent!=Path.GetDirectoryName(next) || parent!=Path.GetDirectoryName(backup) ||
           !Path.GetFileName(next).StartsWith(".orbit-next-",StringComparison.Ordinal) ||
           !Path.GetFileName(backup).StartsWith("OrbitDesk.previous-",StringComparison.Ordinal) ||
           Directory.Exists(backup) || File.Exists(backup) || oldPin==newPin)throw new IOException("NOT_OURS");
        CheckIdle(home);CheckIdle(next);
        ConfirmTree(home,oldPin);
        ConfirmTree(next,newPin);
        if(!ready())throw new IOException("CANCELLED");
        CheckIdle(home);
        MoveDeployment(home,backup);
        try{
            ConfirmTree(backup,oldPin);
            MoveDeployment(next,home);
            try{
                ConfirmTree(home,newPin);
                if(!launch(home))throw new IOException("NEW_VERSION_FAILED");
            }catch{
                CheckIdle(home);
                MoveDeployment(home,next);
                throw;
            }
        }catch{
            if(!Directory.Exists(home) && !File.Exists(home))MoveDeployment(backup,home);
            throw;
        }
    }
}
