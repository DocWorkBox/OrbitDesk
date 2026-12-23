// Offline Windows QA fixture. No production Dot process or browser data folder.
// The only address is served entirely from memory and every permission is denied.
using System;
using System.IO;
using System.Drawing;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed class DotLab : Form {
    const string Origin="https://orbit-fixture.invalid", Target=Origin+"/dots/test";
    const string Html=@"<!doctype html><meta charset=""UTF-8""><title>Local QA</title>
      <style>body{margin:0}header{display:flex;justify-content:center;gap:36px;margin:24px}
      aside,article{position:absolute;top:38px;right:32px}aside{right:120px}</style>
      <header><span id=""qa-name"">青禾 ›</span>
      <button id=""qa-call"" data-testid=""dot-call-button"" aria-label=""发起通话"">☎</button></header>
      <aside><button aria-label=""发起通话"">☎</button></aside>
      <article data-message-id=""fake""><button aria-label=""挂断通话"">☎</button></article>";
    readonly WebView2 view=new WebView2();
    readonly string baseDir=AppDomain.CurrentDomain.BaseDirectory;
    readonly string userData;
    TaskCompletionSource<bool> loaded;
    readonly DotNavigation navigation=new DotNavigation();
    long revision;
    string identity,program;
    CoreWebView2 web;
    int asked,external;
    readonly System.Diagnostics.Stopwatch clock=System.Diagnostics.Stopwatch.StartNew();
    DotMediaGate gate;
    bool allowed,ever;
    public int Result=1;
    protected override bool ShowWithoutActivation {get{return true;}}
    protected override CreateParams CreateParams{
        get{var cp=base.CreateParams;cp.ExStyle|=0x08000000|0x80|0x20;return cp;}
    }
    DotLab(){
        ShowInTaskbar=false;Opacity=0;FormBorderStyle=FormBorderStyle.None;
        StartPosition=FormStartPosition.Manual;
        Bounds=new Rectangle(SystemInformation.VirtualScreen.Left-1600,SystemInformation.VirtualScreen.Top-1100,1160,860);
        view.Dock=DockStyle.Fill;Controls.Add(view);
        userData=Path.Combine(baseDir,"profiles",Guid.NewGuid().ToString("N"));
        Shown+=async(o,e)=>{
            try{
                await Start();
                Write("FIXTURE");
                await Run();
                if(asked!=0 || external!=0)throw new InvalidOperationException("External");
                Result=0;
            }catch(Exception ex){Write("LAB_ERROR_"+ex.GetType().Name.ToUpperInvariant());}
            finally{Close();}
        };
    }
    static void Write(string value){Console.Out.WriteLine(value);Console.Out.Flush();}
    string Read(string name){
        var text=File.ReadAllText(Path.Combine(baseDir,name),Encoding.UTF8);
        if(name!="dot-fixture.js" && !text.Contains("'https://chatgpt.com'"))throw new InvalidDataException();
        return text.Replace("'https://chatgpt.com'","'"+Origin+"'").Replace("__ORBIT_DOCK_SUFFIX__","01AF");
    }
    async Task Start(){
        var opts=new CoreWebView2EnvironmentOptions("--disable-background-networking --disable-component-update --no-first-run --no-default-browser-check --disable-sync --disable-extensions");
        var env=await CoreWebView2Environment.CreateAsync(null,userData,opts);
        await view.EnsureCoreWebView2Async(env);
        web=view.CoreWebView2;web.IsMuted=true;
        var s=web.Settings;
        s.AreDevToolsEnabled=false;s.IsWebMessageEnabled=false;s.AreHostObjectsAllowed=false;
        s.AreDefaultContextMenusEnabled=false;s.IsGeneralAutofillEnabled=false;
        s.IsPasswordAutosaveEnabled=false;s.AreDefaultScriptDialogsEnabled=false;
        web.PermissionRequested+=(o,e)=>{asked++;e.SavesInProfile=false;e.State=CoreWebView2PermissionState.Deny;};
        web.NewWindowRequested+=(o,e)=>{e.Handled=true;external++;};
        web.NavigationStarting+=(o,e)=>{if(e.Uri!=Target){e.Cancel=true;external++;}};
        web.DownloadStarting+=(o,e)=>{e.Cancel=true;external++;};
        web.LaunchingExternalUriScheme+=(o,e)=>{e.Cancel=true;external++;};
        web.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
        web.WebResourceRequested+=(o,e)=>{
            var allowed=e.Request.Uri==Target && e.Request.Method=="GET" && e.ResourceContext==CoreWebView2WebResourceContext.Document;
            if(!allowed && e.Request.Uri!=Origin+"/favicon.ico")external++;
            e.Response=env.CreateWebResourceResponse(new MemoryStream(Encoding.UTF8.GetBytes(allowed?Html:"")),
                allowed?200:403,allowed?"OK":"Blocked","Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; connect-src 'none'; media-src 'none'; frame-src 'none'\r\nPermissions-Policy: microphone=(), camera=(), geolocation=()");
        };
        web.NavigationStarting+=(o,e)=>{++revision;navigation.Start(e.NavigationId);};
        web.NavigationCompleted+=(o,e)=>{
            navigation.Complete(e.NavigationId,e.IsSuccess,web.Source==Target,e.HttpStatusCode,e.WebErrorStatus.ToString());
            loaded.TrySetResult(navigation.Loaded);
        };
        identity=Read("identity.js");program=Read("dot-session.js");
        await web.AddScriptToExecuteOnDocumentCreatedAsync(Read("dot-fixture.js")+"\n"+Read("dock.js"));
        await NewDocument();
    }
    async Task NewDocument(){
        if(gate!=null)await gate.Close();
        allowed=ever=false;
        // Real gate and real page policy, simulated microphone permission only.
        gate=new DotMediaGate(enable=>{
            allowed=enable;ever|=enable;return Task.FromResult(true);
        },cmd=>Exec(program+"('"+cmd+"',atob('L2RvdHMvdGVzdA=='),'青禾',\n"+identity+"\n)"),
            ()=>navigation.Loaded && web.Source==Target?revision:-1,()=>clock.ElapsedMilliseconds);
        await gate.Initialize();
        loaded=new TaskCompletionSource<bool>();
        web.Navigate(Target);
        await WaitDocument();
    }
    async Task WaitDocument(){
        if(await Task.WhenAny(loaded.Task,Task.Delay(10000))!=loaded.Task || !await loaded.Task)
            throw new InvalidOperationException("Load");
        for(int i=0;i<100;i++){
            var state=await Exec("window.__orbitLab?.result()");
            if(state=="IDLE")return;
            if(state!="LOADING"){Write("INIT_"+state);throw new InvalidDataException();}
            await Task.Delay(15);
        }
        throw new TimeoutException();
    }
    async Task<string> Exec(string command){
        var value=await web.ExecuteScriptAsync(command);
        if(value==null || !System.Text.RegularExpressions.Regex.IsMatch(value,"^\"[A-Z_]{2,32}\"$"))return "UNEXPECTED";
        return value.Trim('"');
    }
    async Task Run(){
        // Only fixed QA verbs are accepted. Never evaluate any caller-provided script.
        const string chosen="'青禾'";
        while(true){
            string line=await Task.Run(()=>Console.In.ReadLine());
            if(line==null || line=="CLOSE")return;
            string js;
            switch(line) {
              case "GATE_STANDBY":case "GATE_DIAL":case "GATE_PREPARE":case "GATE_PROBE":case "GATE_LIVE":
                Write(await gate.Command(line.Substring(5)));continue;
              case "GATE_RENEW":
                var idle=await gate.RenewIdle();
                if(idle!=null && !allowed){gate=idle;Write("RENEWED");}else Write("REJECTED");
                continue;
              case "GATE_PARK":case "GATE_HAND_BACK":
                var fresh=await gate.HandBack(line=="GATE_PARK");
                if(fresh!=null && !allowed){gate=fresh;Write("REARMED");}else Write("REJECTED");
                continue;
              case "GATE_NEW_DOCUMENT":
                var replacement=await gate.HandBack();
                if(replacement==null || allowed){Write("REJECTED");continue;}
                gate=replacement;
                loaded=new TaskCompletionSource<bool>();
                var prior=revision;
                navigation.RefreshAfterCall(()=>web.Reload());
                if(navigation.Loaded || gate.Granted || gate.Selected)throw new InvalidOperationException();
                await WaitDocument();
                if(!navigation.Loaded || revision<=prior || allowed || gate.Granted)throw new InvalidOperationException();
                Write("RELOADED");continue;
              case "GATE_CLOSE":await gate.Close();Write(allowed?"OPEN":"CLOSED");continue;
              case "GATE_STATE":Write(allowed?"OPEN":ever?"REVOKED":"CLEAN");continue;
              case "DORMANT":js="window.__orbitLab.dormant()";break;
              case "DIAL":case "PROBE":case "LIVE":case "PREPARE":case "STOP":
                js=program+"('"+line+"',atob('L2RvdHMvdGVzdA=='),"+chosen+",\n"+identity+"\n)";break;
              case "IDENTITY":js=identity+"("+chosen+")";break;
              case "RESULT":js="window.__orbitLab.result()";break;
              case "UNTOUCHED":js="window.__orbitLab.untouched()";break;
              case "RELEASED":js="window.__orbitLab.released()";break;
              case "PARKED":case "CAPTURE_STATE":
                js=program+"('"+line+"',atob('L2RvdHMvdGVzdA=='),'青禾',\n"+identity+"\n)";break;
              case "STATUS":js="window.__orbitDock.status()";break;
              case "RESET":
                if(await Exec("window.__orbitDock.disarm()")!="IDLE")throw new InvalidOperationException("Reset");
                await NewDocument();
                js="window.__orbitLab.result()";break;
              case "FADED":case "GHOST":case "WRAPPER":case "DIM_CALL":case "SPLIT":
              case "SINGLE":case "PUSH":case "SWAP":case "OTHER":case "SIDEBAR":case "AMBIGUOUS":
              case "DISABLED":case "MISSING":case "DUPLICATE":case "BLOCK":case "FALLBACK":case "LOST":case "HANGUP":case "FRESH_MEDIA":case "SAME_GRAPH":
                js="window.__orbitLab.set('"+line+"')";break;
              case "ISOLATION":Write(asked==0 && external==0 && web.IsMuted?"ISOLATED":"ERROR");continue;
              default:throw new ArgumentException("Unknown");
            }
            Write(await Exec(js));
        }
    }
    [STAThread] static int Main(string[] args){
        if(args.Length!=1 || args[0]!="--fixture" || !Console.IsInputRedirected || !Console.IsOutputRedirected)return 2;
        Application.EnableVisualStyles();
        using(var test=new DotLab()){
            Application.Run(test);
            return test.Result;
        }
    }
}
