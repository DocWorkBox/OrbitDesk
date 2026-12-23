// Windows-only lab. No network documents, devices opened, stream requests,
// credentials or production profile. A separate test origin and profile per run.
using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

sealed class AudioVisibility : Form {
    const string Origin="https://audio-lab.invalid", Page=Origin+"/test";
    readonly WebView2 view=new WebView2();
    readonly System.Diagnostics.Stopwatch clock=System.Diagnostics.Stopwatch.StartNew();
    readonly TaskCompletionSource<bool> loaded=new TaskCompletionSource<bool>();
    CoreWebView2 web;
    int result=1, asked, other;
    protected override bool ShowWithoutActivation {get{return true;}}
    protected override CreateParams CreateParams{
        get{var cp=base.CreateParams;cp.ExStyle|=0x08000000|0x80|0x20;return cp;}
    }
    AudioVisibility(){
        FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;Opacity=0;
        StartPosition=FormStartPosition.Manual;
        Bounds=new Rectangle(SystemInformation.VirtualScreen.Left-1400,SystemInformation.VirtualScreen.Top-1100,1160,860);
        view.Dock=DockStyle.Fill;Controls.Add(view);
        Shown+=async(o,e)=>{
            try{
                Task test=Verify();
                if(await Task.WhenAny(test,Task.Delay(18000))==test){await test;result=0;}
                else Console.WriteLine("timeout");
            }catch(Exception ex){Console.WriteLine("failed "+ex.GetType().Name);}
            finally{Close();}
        };
    }
    async Task Open(){
        string profile=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"profiles",Guid.NewGuid().ToString("N"));
        var opts=new CoreWebView2EnvironmentOptions("--disable-background-networking --disable-component-update --no-first-run --no-default-browser-check --disable-sync --disable-extensions --use-fake-device-for-media-stream");
        var env=await CoreWebView2Environment.CreateAsync(null,profile,opts);
        await view.EnsureCoreWebView2Async(env);
        web=view.CoreWebView2;web.IsMuted=true;
        var s=web.Settings;
        s.AreDevToolsEnabled=false;s.IsWebMessageEnabled=false;s.AreHostObjectsAllowed=false;
        s.AreDefaultContextMenusEnabled=false;s.IsGeneralAutofillEnabled=false;
        s.IsPasswordAutosaveEnabled=false;s.AreDefaultScriptDialogsEnabled=false;
        web.PermissionRequested+=(o,e)=>{asked++;e.SavesInProfile=false;e.State=CoreWebView2PermissionState.Deny;};
        web.NavigationStarting+=(o,e)=>{if(e.Uri!=Page){e.Cancel=true;other++;}};
        web.DownloadStarting+=(o,e)=>{e.Cancel=true;other++;};
        web.NewWindowRequested+=(o,e)=>{e.Handled=true;other++;};
        web.LaunchingExternalUriScheme+=(o,e)=>{e.Cancel=true;other++;};
        web.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
        web.WebResourceRequested+=(o,e)=>{
            bool ok=e.Request.Uri==Page && e.Request.Method=="GET" && e.ResourceContext==CoreWebView2WebResourceContext.Document;
            if(!ok && e.Request.Uri!=Origin+"/favicon.ico")other++;
            string policy="Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'none'; form-action 'none'; base-uri 'none'\r\nPermissions-Policy: camera=(), microphone=(self), speaker-selection=(self), geolocation=()";
            e.Response=env.CreateWebResourceResponse(new MemoryStream(Encoding.UTF8.GetBytes(ok?"<!doctype html><title>Orbit QA</title>":"")),
                ok?200:403,ok?"OK":"Blocked",policy);
        };
        web.NavigationCompleted+=(o,e)=>loaded.TrySetResult(e.IsSuccess && web.Source==Page);
        web.Navigate(Page);
        if(!await loaded.Task)throw new InvalidDataException();
    }
    async Task<bool> Stored(){
        foreach(var setting in await web.Profile.GetNonDefaultPermissionSettingsAsync()){
            if(setting.PermissionKind==CoreWebView2PermissionKind.Microphone && setting.PermissionState==CoreWebView2PermissionState.Allow)return true;
        }
        return false;
    }
    async Task Apply(bool allow){
        if(web.Source!=Page)throw new InvalidOperationException();
        await web.Profile.SetPermissionStateAsync(CoreWebView2PermissionKind.Microphone,Origin,
            allow?CoreWebView2PermissionState.Allow:CoreWebView2PermissionState.Default);
        if(await Stored()!=allow)throw new InvalidOperationException();
    }
    // Only booleans cross the host boundary. This page never requests a stream,
    // creates a media player, connects speakers or retains device information.
    async Task<string> Names(){
        if(web.Source!=Page)throw new InvalidOperationException();
        await web.ExecuteScriptAsync(@"(()=>{
          window.qa='PENDING';
          if(document.visibilityState!=='visible'){window.qa='OCCLUDED';return;}
          navigator.mediaDevices.enumerateDevices().then(items=>{
            const present=kind=>items.some(d=>d.kind===kind && d.label && d.deviceId && !['communications','default'].includes(d.deviceId));
            window.qa=(present('audioinput')?'IN':'NOIN')+'_'+(present('audiooutput')?'OUT':'NOOUT');
          },()=>{window.qa='ERROR';});
        })()");
        for(int i=0;i<120;i++){
            await Task.Delay(20);
            string data=await web.ExecuteScriptAsync("window.qa");
            switch(data){
              case "\"IN_OUT\"":case "\"NOIN_OUT\"":case "\"IN_NOOUT\"":case "\"NOIN_NOOUT\"":
              case "\"OCCLUDED\"":case "\"ERROR\"":return data.Trim('"');
              case "\"PENDING\"":break;
              default:throw new InvalidDataException();
            }
        }
        return "TIMEOUT";
    }
    async Task Verify(){
        await Open();
        var gate=new DotMediaGate(Apply,action=>Task.FromResult(action=="CHECK"?"PRESENT":"PREPARING"),
            ()=>web.Source==Page?1:-1,()=>clock.ElapsedMilliseconds);
        await gate.Initialize();
        if(await gate.Command("STANDBY")!="CHECKING")throw new InvalidOperationException();
        await Task.Delay(300);
        if(await gate.Command("STANDBY")!="READY" || await Stored())throw new InvalidOperationException();
        Console.WriteLine("standby saved=false");
        string flags="";Task cleanup;
        try{
            if(await gate.Command("PREPARE")!="PREPARING" || !await Stored())throw new InvalidOperationException();
            flags=await Names();
            Console.WriteLine("activated "+flags);
        }finally{
            cleanup=gate.Close();
        }
        await cleanup;
        if(await Stored() || asked!=0 || other!=0 || !web.IsMuted)throw new InvalidOperationException();
        Console.WriteLine("released saved=false requests="+asked+" outside="+other);
        if(flags!="IN_OUT")throw new InvalidOperationException();
    }
    [STAThread] public static int Main(string[] args){
        if(args.Length!=1 || args[0]!="--local-fixture")return 2;
        Application.EnableVisualStyles();
        using(var form=new AudioVisibility()){Application.Run(form);return form.result;}
    }
}
