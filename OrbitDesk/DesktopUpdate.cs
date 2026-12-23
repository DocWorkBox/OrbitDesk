// Desktop UI side of the update transaction. Only the signed target version
// and numeric progress cross the WebView boundary, never paths or commands.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Map=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk {
    CancellationTokenSource desktopCancel;
    bool desktopCommit,desktopClosing,desktopApplied;
    EventWaitHandle desktopReady;
    bool DesktopUpdateBusy {get{return desktopCancel!=null;}}
    static readonly string InstallRoot=Root.TrimEnd('\\');
    static readonly string[] UpdatePhases={"check","delta","rebuild","fallback","full","verify","stage","ready","restart"};

    void AwaitUpdateStartup(){
        var token=Environment.GetEnvironmentVariable("ORBIT_UPDATE_READY");
        Environment.SetEnvironmentVariable("ORBIT_UPDATE_READY",null);
        if(probe || !Regex.IsMatch(token??"",@"\A[a-f0-9]{32}\z"))return;
        try{desktopReady=EventWaitHandle.OpenExisting(@"Local\OrbitDesk.Updated."+token);}
        catch{return;}
        deadline.Interval=32000;
        deadline.Tick+=(s,e)=>{deadline.Stop();if(desktopReady!=null)Close();};
        deadline.Start();
        FormClosed+=(s,e)=>{if(desktopReady!=null)desktopReady.Dispose();};
    }
    void ConfirmDesktopStarted(){
        if(desktopReady==null || !gotStatus || IsDisposed || browser.CoreWebView2==null ||
            browser.CoreWebView2.Source!=Home)return;
        deadline.Stop();
        desktopReady.Set();desktopReady.Dispose();desktopReady=null;
        desktopApplied=true;
        StartBandWatch();
    }
    void DesktopProgress(int id,string phase,int value=0,int total=0){
        if(!UpdatePhases.Contains(phase) || total<0 || total>180000000 || value<0 || value>total)return;
        try{
            BeginInvoke((Action)(()=>{
                if(IsDisposed || !DesktopUpdateBusy || browser.CoreWebView2==null ||
                    browser.CoreWebView2.Source!=Home)return;
                browser.CoreWebView2.PostWebMessageAsJson(Json().Serialize(new {
                    id=id,phase=phase,value=value,total=total,@event="desktopUpdate"
                }));
            }));
        }catch(InvalidOperationException){}
    }
    static bool ValidPin(string value){
        return Regex.IsMatch(value??"",@"\A[a-f0-9]{64}\z");
    }
    static readonly string[] UpdaterErrors={"UPDATE_NETWORK","UPDATE_MANUAL","UPDATE_SIGNATURE","UPDATE_INVALID",
        "UPDATE_SPACE","UPDATE_CANCELLED","UPDATE_CHANGED","UPDATE_STORAGE","UPDATE_LOCAL"};
    Map PrepareDesktop(int request,string token,string version,CancellationToken cancel){
        var cmd=new ProcessStartInfo(Worker,"--prepare-desktop"){
            WorkingDirectory=InstallRoot,UseShellExecute=false,CreateNoWindow=true,
            StandardOutputEncoding=Utf8,StandardErrorEncoding=Utf8,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true
        };
        using(var child=Process.Start(cmd)){
            var errors=child.StandardError.ReadToEndAsync();
            var input=child.StandardInput;
            input.WriteLine(Json().Serialize(new {id=token,version=version}));input.Flush();
            using(cancel.Register(()=>{try{input.Close();}catch{}})){
                Map result=null;
                while(true){
                    var pending=child.StandardOutput.ReadLineAsync();
                    if(!pending.Wait(90000))return Error("UPDATE_NETWORK");
                    string line=pending.Result;
                    if(line==null)break;
                    if(line.Length>1024)return Error("UPDATE_INVALID");
                    var row=Json().Deserialize<Map>(line);
                    if(row.ContainsKey("ok")){result=row;break;}
                    if(row.ContainsKey("value") && row["value"] is int && row.ContainsKey("total") && row["total"] is int)
                        DesktopProgress(request,TextOf(row,"phase"),(int)row["value"],(int)row["total"]);
                }
                if(!child.WaitForExit(12000) || child.ExitCode!=0 || result==null)
                    return Error("UPDATE_INVALID");
                if(!Ok(result)){
                    var code=TextOf(result,"error");
                    return Error(UpdaterErrors.Contains(code)?code:"UPDATE_INVALID");
                }
                if(!ValidPin(TextOf(result,"old")) || !ValidPin(TextOf(result,"new")))return Error("UPDATE_INVALID");
                return result;
            }
        }
    }
    static Map UpdateIdleCheck(string version){
        var state=ToWorker("status",new Map());
        if(!Ok(state))return Error("UPDATE_BUSY");
        var releases=(Map)state["updates"];
        if(!Flag(releases,"pcNew") || TextOf(releases,"pc")!=version)return Error("UPDATE_CHANGED");
        var voice=(Map)state["voice"];
        if(Flag(voice,"running") && (Flag(voice,"panel_only") || !Flag(voice,"fresh") ||
           !(new[]{"LOCAL_KEYWORD","BUTTON_READY","DOCK_OFFLINE","MIC_BUSY","AUDIO_BUSY","MEDIA_BUSY",
                    "NO_METER","MIC_ERROR","PARTIAL_PORTS","LOCKED","CHECK_REQUIRED","NOT_BOUND",
                    "WEB_RETRY","NOT_READY","NETWORK_ERROR","HOST_TIMEOUT"}).Contains(TextOf(voice,"state"))))
            return Error("UPDATE_CALL");
        var link=(Map)((Map)state["band"])["link"];
        if(Flag(link,"running") && (TextOf(link,"route")!="direct" || !Flag(link,"fresh") ||
           !new[]{"ACK","SENT"}.Contains(TextOf(link,"state")) || !Flag(BandPreference(link),"enabled")))
            return Error("UPDATE_BAND");
        return new Map{{"ok",true}};
    }
    // Only workers in this exact installation see a per-PID stop request.
    // A running call does not service the request. MCP and other apps stay put.
    sealed class PauseGroup:IDisposable {
        readonly List<EventWaitHandle> events=new List<EventWaitHandle>();
        readonly List<EventWaitHandle> voices=new List<EventWaitHandle>();
        public bool Resume {get{return voices.Any(x=>x.WaitOne(0));}}
        public bool Retired;
        EventWaitHandle Make(string name){
            bool created;
            var signal=new EventWaitHandle(false,EventResetMode.ManualReset,name,out created);
            events.Add(signal);
            if(!created)throw new IOException("BUSY");
            return signal;
        }
        public bool Release(){
            foreach(var proc in Process.GetProcessesByName("OrbitWorker"))using(proc){
                string path;
                try{path=proc.MainModule.FileName;}catch{continue;}
                if(!String.Equals(path,Worker,StringComparison.OrdinalIgnoreCase))continue;
                var key=@"Local\OrbitDesk.Update."+proc.Id;
                voices.Add(Make(key+".voice"));
                Make(key+".band");Make(key).Set();
            }
            if(Present(WatchVersion)){
                try{using(var quit=EventWaitHandle.OpenExisting(WatchRetire))quit.Set();Retired=true;}
                catch(WaitHandleCannotBeOpenedException){}
            }
            for(int i=0;i<65;i++){
                if(!OrbitInstaller.InUse(InstallRoot,Process.GetCurrentProcess().Id))return true;
                Thread.Sleep(200);
            }
            return false;
        }
        public void Dispose(){
            foreach(var e in events)e.Dispose();
        }
    }
    static void Rearm(bool voice,bool watch){
        if(watch)try{StartBandWatch();}catch{}
        if(voice)try{
            using(Process.Start(new ProcessStartInfo(Worker,"--restore-standby"){
                WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true
            })){}
        }catch{}
    }
    static Process StartSwap(string file,string token,string oldPin,string newPin){
        using(var raw=typeof(Desk).Assembly.GetManifestResourceStream("Orbit.Update"))
        using(var outFile=new FileStream(file,FileMode.CreateNew,FileAccess.Write,FileShare.None))
            raw.CopyTo(outFile);
        var cmd=new ProcessStartInfo(file){
            WorkingDirectory=Path.GetDirectoryName(file),UseShellExecute=false,CreateNoWindow=true,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true
        };
        var child=Process.Start(cmd);
        using(var process=Process.GetCurrentProcess()){
            child.StandardInput.WriteLine(process.Id+"|"+process.StartTime.ToUniversalTime().Ticks+"|"+
                token+"|"+oldPin+"|"+newPin);
            child.StandardInput.Flush();
        }
        return child;
    }
    async Task<Map> UpdateDesktop(string action,Map args,int id){
        if(action=="cancelDesktop"){
            if(!DesktopUpdateBusy || desktopCommit || args.Count!=0)return Error("BUSY");
            desktopCancel.Cancel();return new Map{{"ok",true}};
        }
        if(!gotStatus || !ActivePairWindow() || probe || PhoneKit.Included)return Error("CANCELLED");
        string version=TextOf(args,"version");
        if(args.Count!=1 || !Regex.IsMatch(version,@"\A(0|[1-9][0-9]{0,5})(\.(0|[1-9][0-9]{0,5})){2}\z"))
            return Error("INVALID_ARGUMENTS");
        if(DesktopUpdateBusy || busy || checkingRelease || uploading || localTest!=null || Present(JoinKey))
            return Error("UPDATE_BUSY");
        bool free;
        using(var radio=new Mutex(false,RadioJob,out free)){
            if(!free)return Error("UPDATE_BUSY");
            string token=Guid.NewGuid().ToString("N");
            string next=Path.Combine(Path.GetDirectoryName(InstallRoot),".orbit-next-"+token);
            string agent=Path.Combine(Path.GetTempPath(),"OrbitDesk.Update."+token+".exe");
            string newPin=null;
            Process swap=null;
            busy=checkingRelease=true;
            desktopCancel=new CancellationTokenSource(720000);
            var cancel=desktopCancel.Token;
            try{
                CancelNearby();
                var check=await Task.Run(()=>UpdateIdleCheck(version));
                if(!Ok(check))return check;
                cancel.ThrowIfCancellationRequested();
                var prepared=await Task.Run(()=>PrepareDesktop(id,token,version,cancel));
                if(!Ok(prepared))return prepared;
                newPin=TextOf(prepared,"new");
                cancel.ThrowIfCancellationRequested();
                DesktopProgress(id,"ready");
                swap=StartSwap(agent,token,TextOf(prepared,"old"),newPin);
                var line=swap.StandardOutput.ReadLineAsync();
                if(await Task.WhenAny(line,Task.Delay(60000,cancel))!=line || await line!="READY")
                    return Error(cancel.IsCancellationRequested?"UPDATE_CANCELLED":"UPDATE_TEST");
                cancel.ThrowIfCancellationRequested();
                check=await Task.Run(()=>UpdateIdleCheck(version));
                if(!Ok(check))return check;
                if(IsDisposed || !Visible || browser.CoreWebView2==null || browser.CoreWebView2.Source!=Home)
                    return Error("UPDATE_CANCELLED");
                cancel.ThrowIfCancellationRequested();
                desktopCommit=true;
                DesktopProgress(id,"restart");
                using(var workers=new PauseGroup()){
                    try{
                        if(!await Task.Run(()=>workers.Release()))return Error("UPDATE_BUSY");
                        swap.StandardInput.WriteLine(workers.Resume?"RESUME":"APPLY");
                        swap.StandardInput.Flush();
                        desktopClosing=true;
                        BeginInvoke((Action)(()=>Close()));
                        return new Map{{"ok",true},{"restarting",true}};
                    }finally{
                        if(!desktopClosing)Rearm(workers.Resume,workers.Retired);
                    }
                }
            }catch(OperationCanceledException){return Error("UPDATE_CANCELLED");}
            catch(UnauthorizedAccessException){return Error("UPDATE_STORAGE");}
            catch(Exception){return Error(cancel.IsCancellationRequested?"UPDATE_CANCELLED":"UPDATE_TEST");}
            finally{
                if(!desktopClosing){
                    if(swap!=null){
                        try{swap.StandardInput.Close();}catch{}
                        try{if(await Task.Run(()=>swap.WaitForExit(4000)))File.Delete(agent);}catch{}
                    }
                    if(newPin!=null)try{await Task.Run(()=>OrbitInstaller.Discard(next,newPin));}catch{}
                }
                if(swap!=null)swap.Dispose();
                desktopCancel.Dispose();desktopCancel=null;
                busy=checkingRelease=desktopCommit=false;
            }
        }
    }
}
