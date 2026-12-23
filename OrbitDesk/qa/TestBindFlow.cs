// Test-only stubs. The build does not include Shared.cs, DockTarget.cs or any
// actual account APIs. An offline WebView is pointed exclusively at .invalid.
using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class DockTarget {
    public const string Suffix="01AF";
    public const bool Valid=true;
}

static class DotProfile {
    const string Origin="https://orbit-bind.invalid";
    public const string DirectoryUrl=Origin+"/dots";
    public static readonly string Lab=AppDomain.CurrentDomain.BaseDirectory;
    static readonly string id=Guid.NewGuid().ToString("N");
    public static CoreWebView2 Web;
    public static int External,Stored;
    public static bool Refuse;
    public static string Case="";
    public static string Load(out string nickname){nickname="青禾";throw new InvalidOperationException("No profile in QA");}
    public static string Rate="";
    public static bool Bound(){return Stored==1;}
    public static bool Test(){return false;}
    public static string StatusPath(){return Path.Combine(Lab,"fixture-"+id+".status");}
    public static bool ValidName(string str){return str!=null && !String.IsNullOrWhiteSpace(str) && str.Length<=64;}
    public static string Argument(string value){
        if(value!="青禾" && value!="青苗")throw new InvalidOperationException("fixture data");
        return "'"+value+"'";
    }
    public static string Select(string url){
        if(url==DirectoryUrl || url==DirectoryUrl+"/second" || Case=="login" && url==DirectoryUrl+"/login")return url;
        return null;
    }
    public static bool SignIn(Uri url){return url==null || url.Host!="orbit-bind.invalid" || url.AbsolutePath=="/dots/login";}
    public static void Save(string url,string name){
        if(Refuse)throw new IOException("simulated write failure");
        if(url!=DirectoryUrl+"/second" || name!="青禾")throw new InvalidDataException();
        Stored++;Rate="DONE";
    }
    const string Html=@"<!doctype html><meta charset='utf-8'>
       <style>body{margin:0}header{display:flex;justify-content:center;gap:50px;padding:0 24px 4px}button{height:55px}
       main{margin:0 33%}#phone{min-width:80px}article{padding-top:2px}</style>
       <header><button id='hero'>青禾 ›</button><button id='phone' aria-label='发起通话'>☎</button></header>
       <main><article data-message-id='fixture'><span>青苗</span><button aria-label='发起通话'>☎</button></article></main>";
    public static async Task<CoreWebView2> Init(WebView2 view,bool setup){
        if(!setup && Case=="")throw new InvalidOperationException();
        var options=new CoreWebView2EnvironmentOptions("--disable-background-networking --disable-component-update --no-first-run --no-default-browser-check --disable-sync --disable-extensions");
        var env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(Lab,"profiles",id),options);
        await view.EnsureCoreWebView2Async(env);
        var web=Web=view.CoreWebView2;
        web.IsMuted=true;
        web.Settings.IsWebMessageEnabled=false;web.Settings.AreHostObjectsAllowed=false;
        web.Settings.AreDevToolsEnabled=false;web.Settings.IsPasswordAutosaveEnabled=false;
        web.Settings.IsGeneralAutofillEnabled=false;
        web.PermissionRequested+=(s,e)=>{e.State=CoreWebView2PermissionState.Deny;e.SavesInProfile=false;External++;};
        web.NavigationStarting+=(s,e)=>{if(Select(e.Uri)==null){e.Cancel=true;External++;}};
        web.NewWindowRequested+=(s,e)=>{e.Handled=true;External++;};
        web.DownloadStarting+=(s,e)=>{e.Cancel=true;External++;};
        web.LaunchingExternalUriScheme+=(s,e)=>{e.Cancel=true;External++;};
        var body=Html;
        if(Case=="wrong")body=body.Replace("青禾 ›","青苗 ›");
        if(Case=="faded")body=body.Replace("id='hero'","id='hero' style='opacity:0'");
        if(Case=="ghost")body=body.Replace("青禾 ›","<span style='opacity:0'>青禾 ›</span>");
        if(Case=="dim-phone")body=body.Replace("id='phone'","id='phone' style='opacity:0.02'");
        if(Case=="no-phone")body=body.Replace("id='phone'","id='phone' disabled");
        if(Case=="duplicate")body=body.Replace("</header>","<button aria-label='呼叫'>☎</button></header>");
        if(Case=="timeout")body="<h1>正在载入</h1>";
        web.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
        web.WebResourceRequested+=(s,e)=>{
            bool page=e.Request.Method=="GET" && e.ResourceContext==CoreWebView2WebResourceContext.Document && Select(e.Request.Uri)!=null;
            if(!page && e.Request.Uri!=Origin+"/favicon.ico")External++;
            e.Response=env.CreateWebResourceResponse(new MemoryStream(Encoding.UTF8.GetBytes(page?body:"")),
                page?200:403,page?"OK":"Blocked","Content-Type: text/html; charset=utf-8\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; frame-src 'none'\r\nPermissions-Policy: microphone=(), camera=(), geolocation=()");
        };
        await web.AddScriptToExecuteOnDocumentCreatedAsync("window.n=0;document.addEventListener('click',()=>window.n++);");
        if(Case=="changed")await web.AddScriptToExecuteOnDocumentCreatedAsync(
            "addEventListener('DOMContentLoaded',()=>setTimeout(()=>document.getElementById('hero').textContent='青苗',530))");
        if(Case=="different")await web.AddScriptToExecuteOnDocumentCreatedAsync(
            "addEventListener('DOMContentLoaded',()=>setTimeout(()=>history.pushState({},'', '/dots'),480))");
        return web;
    }
}

static class TestBindFlow {
    static int n;
    static void Check(bool ok,string reason){n++;if(!ok)throw new InvalidOperationException(reason);}
    static async Task Until(Func<bool> test,string reason,int ms=4000){
        for(int i=0;i<ms/50&&!test();i++)await Task.Delay(50);
        Check(test(),reason);
    }
    static bool Flag(string value){
        string name=DotProfile.StatusPath();
        try{return File.Exists(name)&&File.ReadAllText(name,Encoding.ASCII)==value;}catch{return false;}
    }
    static async Task Verify(DotSetup panel){
        var h=panel.Controls.OfType<BindingHeader>().Single();
        await Until(()=>Flag("NAME_REQUIRED"),"open",15000);
        Check(!h.Bind.Enabled&&!h.Consent.Enabled,"login not sufficient");
        h.Nickname.Text="青苗";
        await Until(()=>Flag("PHONE_ONLY"),"ignore transcript");
        Check(!h.Bind.Enabled&&!h.Consent.Enabled,"wrong nickname");
        h.Nickname.Text="青禾";
        await Until(()=>Flag("VERIFIED"),"match");
        Check(h.Consent.Enabled&&!h.Bind.Enabled,"explicit consent needed");
        h.Consent.Checked=true;
        Check(h.Bind.Enabled,"enabled");
        var web=DotProfile.Web;
        await web.ExecuteScriptAsync("history.pushState({},'', '/dots/second')");
        await Until(()=>!h.Consent.Checked&&!h.Bind.Enabled,"reset on same document route");
        await Until(()=>Flag("VERIFIED"),"updated route");
        Check(!h.Consent.Checked,"no reused approval");
        await web.ExecuteScriptAsync("document.getElementById('phone').hidden=true");
        await Until(()=>Flag("NAME_ONLY"),"no phone");
        Check(h.Consent.Enabled&&!h.Bind.Enabled&&h.Status.Text.Contains("暂未发现"),"no phone label");
        await web.ExecuteScriptAsync("document.getElementById('phone').hidden=false");
        await Until(()=>Flag("VERIFIED"),"phone back");
        h.Consent.Checked=true;
        DotProfile.Refuse=true;h.Bind.PerformClick();
        await Until(()=>Flag("SAVE_ERROR"),"write error");
        await Task.Delay(790);
        Check(!h.Consent.Checked&&!h.Bind.Enabled&&h.Status.Text.Contains("未完成"),"stable save error");
        h.Nickname.Text="青苗";h.Nickname.Text="青禾";
        await Until(()=>Flag("VERIFIED"),"recheck");
        Check(!h.Consent.Checked&&!h.Bind.Enabled,"consent after failure");
        h.Consent.Checked=true;
        Check(await web.ExecuteScriptAsync("window.n")=="0","no page clicks");
        Check(DotProfile.External==0 && DotProfile.Stored==0,"no network or write");
        DotProfile.Refuse=false;
        h.Bind.PerformClick();
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] public static int Main(){
        SetProcessDPIAware();Application.EnableVisualStyles();
        using(var form=new DotSetup()){
            form.Opacity=0;form.ShowInTaskbar=false;form.StartPosition=FormStartPosition.Manual;
            form.Bounds=new Rectangle(SystemInformation.VirtualScreen.Left-2500,SystemInformation.VirtualScreen.Top-1700,1000,795);
            bool error=false;
            var timeout=new System.Windows.Forms.Timer{Interval=30000};
            timeout.Tick+=(s,e)=>{error=true;Console.WriteLine("FLOW_TIMEOUT");form.Close();};
            form.Shown+=async(s,e)=>{
                timeout.Start();
                try{await Verify(form);}
                catch(Exception ex){error=true;Console.WriteLine("FLOW_ERROR "+ex.GetType().Name+" "+ex.Message);form.Close();}
            };
            Application.Run(form);
            timeout.Stop();timeout.Dispose();
            if(error || DotProfile.External!=0 || DotProfile.Stored!=1 || !Flag("BOUND"))return 1;
            Console.WriteLine("BIND_FLOW_OK "+n);
            var variants=new[]{"matching","changed","wrong","no-phone","duplicate","timeout","login","different","faded","ghost","dim-phone"};
            foreach(string variant in variants){
                DotProfile.Case=variant;
                string url=variant=="login"?DotProfile.DirectoryUrl+"/login":DotProfile.DirectoryUrl+"/second";
                using(var probe=new BindingCheck(url,"青禾",4)){
                    Application.Run(probe);
                    int expected=variant=="matching"?0:variant=="login"?7:
                        variant=="wrong" || variant=="changed" || variant=="faded" || variant=="ghost"?8:
                        variant=="no-phone" || variant=="duplicate" || variant=="dim-phone"?9:10;
                    Console.WriteLine("SILENT_HEADER "+variant+" result="+probe.Result);
                    if(probe.Result!=expected || DotProfile.External!=0 || DotProfile.Stored!=1 || !Flag("BOUND"))return 2;
                }
            }
            Console.WriteLine("SILENT_HEADER_OK "+variants.Length);return 0;
        }
    }
}
