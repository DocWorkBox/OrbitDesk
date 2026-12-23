// Isolated path checks. A missing user folder must never become a relative path.
using System;
using System.IO;

static class TestStorage {
    static void Require(bool ok) { if(!ok)throw new Exception("storage invariant"); }
    static void Main(){
        string tmp=Path.GetFullPath(Path.GetTempPath()).TrimEnd('\\');
        foreach(string path in new[]{null,"","  ",".","..","OrbitDesk",@"\Relative",@"X:Relative",@"X:\",
                                     @"\\host\share",@"\\?\X:\user",@"X:\temp\..",@"X:\temp:db",
                                     tmp+@"\..\other",tmp+@"\x\..\y",tmp+@"\bad.",tmp+@"\bad "})
            Require(!OrbitFolders.Valid(path));
        Require(OrbitFolders.Valid(tmp) && OrbitFolders.Valid(tmp+"\\"));
        Require(OrbitFolders.Valid(@"C:\Users\测试 帐号\AppData\Local"));
        string old=Environment.GetEnvironmentVariable("LOCALAPPDATA");
        try{
            foreach(string path in new[]{"","folder",tmp+@"\missing-"+Guid.NewGuid().ToString("N")}){
                Environment.SetEnvironmentVariable("LOCALAPPDATA",path);
                Require(!OrbitFolders.Ready());
                bool rejected=false;
                try{OrbitFolders.User("Interface");}
                catch(IOException){rejected=true;}
                Require(rejected);
            }
            Environment.SetEnvironmentVariable("LOCALAPPDATA",tmp+"\\");
            Require(OrbitFolders.Ready());
            Require(OrbitFolders.User("Interface")==Path.Combine(tmp,"OrbitDesk","Interface"));
            Require(OrbitFolders.Local()==tmp);
        }finally{
            Environment.SetEnvironmentVariable("LOCALAPPDATA",old);
        }
        Console.WriteLine("PASS desktop paths");
    }
}
