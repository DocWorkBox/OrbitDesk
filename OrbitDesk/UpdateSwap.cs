// Embedded in OrbitDesk.exe. Runs outside the installation, without elevation.
// No URL, directory, executable name, shell command or launch arguments are
// accepted from the desktop web view, stdin or a file in the update directory.
using System;
using System.Diagnostics;
using System.IO;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

partial class OrbitInstaller {
    static bool Clean(string folder) {
        try{CheckIdle(folder);return true;}catch(IOException){return false;}
    }

    static ProcessStartInfo StartInfo(string dir,string relative,string arg){
        return new ProcessStartInfo(Path.Combine(dir,relative),arg){
            WorkingDirectory=dir,UseShellExecute=false,CreateNoWindow=true
        };
    }
    static bool Smoke(string dir){
        using(var p=Process.Start(StartInfo(dir,"OrbitDesk.exe","--self-test"))){
            return p!=null && p.WaitForExit(40000) && p.ExitCode==0;
        }
    }
    static bool OpenWindow(string home,string token){
        using(var ready=new EventWaitHandle(false,EventResetMode.ManualReset,
                                           @"Local\OrbitDesk.Updated."+token)){
            var cmd=StartInfo(home,"OrbitDesk.exe","--overview");
            cmd.EnvironmentVariables["ORBIT_UPDATE_READY"]=token;
            using(var child=Process.Start(cmd)){
                for(int i=0;i<250;i++){
                    if(child.HasExited)return false;
                    if(ready.WaitOne(160))return !child.HasExited;
                }
                // Never force-stop a user process. The new window exits on its
                // own initialization timeout before the rollback deadline.
                return ready.WaitOne(0) && !child.HasExited;
            }
        }
    }
    static void Reopen(string home){
        try{using(Process.Start(StartInfo(home,"OrbitDesk.exe","--overview"))){}}
        catch{}
    }
    static void RestoreVoice(string home){
        try{
            using(Process.Start(StartInfo(home,@"engine\OrbitWorker.exe","--restore-standby"))){}
        }catch{}
    }
    static bool Hex(string input,int length){
        return input!=null && input.Length==length && Regex.IsMatch(input,@"\A[a-f0-9]+\z");
    }
    static string Read(int limit) {
        var data=new char[limit];
        int n=0;
        for(;;){
            int ch=Console.In.Read();
            if(ch<0)throw new IOException();
            if(ch=='\n')return new string(data,0,n);
            if(ch=='\r')continue;
            if(n>=limit || ch>127)throw new IOException();
            data[n++]=(char)ch;
        }
    }
    static bool WaitIdle(string home){
        for(int i=0;i<65;i++){
            if(Clean(home))return true;
            Thread.Sleep(200);
        }
        return false;
    }
    static void Warn(string text){
        try{MessageBox.Show(text,"星眸桌搭 · 软件更新",MessageBoxButtons.OK,MessageBoxIcon.Warning);}catch{}
    }
    [STAThread] static int Main(string[] args){
        if(args.Length!=0 || !Console.IsInputRedirected || !Console.IsOutputRedirected)return 2;
        string home=null,next=null,backup=null,oldPin=null,newPin=null;
        bool release=false,voice=false;
        try{
            string[] s=Read(256).Split('|');
            if(s.Length!=5 || !Hex(s[2],32) || !Hex(s[3],64) || !Hex(s[4],64) || s[3]==s[4])return 3;
            var id=s[2];oldPin=s[3];newPin=s[4];
            if(!String.Equals(Path.GetFileName(Application.ExecutablePath),"OrbitDesk.Update."+id+".exe",
                              StringComparison.OrdinalIgnoreCase))return 4;
            using(var parent=Process.GetProcessById(Int32.Parse(s[0]))){
                if(parent.SessionId!=Process.GetCurrentProcess().SessionId ||
                   parent.StartTime.ToUniversalTime().Ticks!=Int64.Parse(s[1]))return 5;
                var live=parent.MainModule.FileName;
                if(!String.Equals(Path.GetFileName(live),"OrbitDesk.exe",StringComparison.OrdinalIgnoreCase))return 6;
                home=Path.GetDirectoryName(live);
                string root=Path.GetDirectoryName(home);
                next=Path.Combine(root,".orbit-next-"+id);
                backup=Path.Combine(root,"OrbitDesk.previous-"+DateTime.Now.ToString("yyyyMMdd-HHmmss-fff"));
                ConfirmTree(home,oldPin);
                ConfirmTree(next,newPin);
                if(!Smoke(next))return 7;
                Console.WriteLine("READY");Console.Out.Flush();
                var command=Read(16);
                if(command!="APPLY" && command!="RESUME")return 8;
                voice=command=="RESUME";
                if(!parent.WaitForExit(16000))return 9;
            }
            release=true;
            if(!WaitIdle(home))throw new IOException("RUNNING");
            Exchange(home,next,backup,oldPin,newPin,delegate(string target){
                return Smoke(target) && OpenWindow(target,id);
            },delegate{return true;});
            if(voice)RestoreVoice(home);
            return 0;
        }catch{
            if(!release)return 10;
            bool restored=false;
            try{
                ConfirmTree(home,oldPin);
                restored=true;
                Reopen(home);
                if(voice)RestoreVoice(home);
                Discard(next,newPin);
            }catch{}
            Warn(restored ?
                "新版未能启动，已保留并重新打开原版。请关闭占用星眸文件的程序后重试。" :
                "未能完成更新，已保留程序文件。请检查原目录及同级的 OrbitDesk.previous 备份。");
            return 11;
        }
    }
}
