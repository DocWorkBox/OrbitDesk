using System;
using System.Reflection;
using System.IO;
using System.Text;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.Web.Script.Serialization;
using Map=System.Collections.Generic.Dictionary<string,object>;

// Compile the actual message receiver from Desk.cs. No user window, network,
// worker, consent control, browser profile or production start-up code.
sealed class FixtureHost:Form {
    internal readonly WebView2 browser=new WebView2();
    const string Home="about:blank";
    readonly bool probe=false,exampleBand=false,exampleSweep=false,exampleDesktop=false;
    bool gotStatus;
    internal bool inside;
    internal TaskCompletionSource<bool> result=new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
    static JavaScriptSerializer Json(){return new JavaScriptSerializer();}
    static string TextOf(Map d,string k){return d.ContainsKey(k)?(d[k] as string??""):"";}
    static Map Error(string code){return new Map{{"ok",false},{"error",code}};}
    static bool Ok(Map d){return d!=null && d.ContainsKey("ok") && true.Equals(d["ok"]);}
    // Production Receive goes here
    Task<Map> HandleRequest(string action,Map args,int id){
        try{
            if(action!="ownerBand" || id!=42 || args.Count!=1 || !args.ContainsKey("device_id"))
                throw new InvalidOperationException("fixture message");
            // Simulate ShowDialog's synchronous nested pump without ever showing
            // a window, taking focus or pressing a client button. An initialization
            // blocked by the outer WebMessageReceived used to hang here.
            Console.WriteLine("modal pump: inside source WebMessageReceived="+inside);
            var timer=System.Diagnostics.Stopwatch.StartNew();
            var work=OwnerSurfaceLab.Open();
            while(!work.IsCompleted && timer.ElapsedMilliseconds<11000){
                Application.DoEvents();
                System.Threading.Thread.Sleep(5);
            }
            if(!work.IsCompleted)throw new TimeoutException("Private WebView blocked at "+OwnerSurfaceLab.LastStep);
            work.GetAwaiter().GetResult();
            if(inside)throw new InvalidOperationException("nested inside WebMessageReceived");
            Console.WriteLine("render through message pump in "+timer.ElapsedMilliseconds+" ms");
            result.TrySetResult(true);
        }catch(Exception ex){result.TrySetException(ex);}
        return Task.FromResult(new Map{{"ok",true}});
    }
    internal async Task Test(){
        Controls.Add(browser);
        var hidden=Handle;
        var child=browser.Handle;
        var env=await CoreWebView2Environment.CreateAsync(null,OrbitFolders.User("Interface"));
        await browser.EnsureCoreWebView2Async(env);
        var web=browser.CoreWebView2;
        web.WebMessageReceived+=(s,e)=>{
            inside=true;
            try{Receive(s,e);}
            finally{inside=false;}
        };
        web.NavigateToString("<!doctype html><script>window.chrome.webview.postMessage({action:'ownerBand',id:42,args:{device_id:'1234567812345678'}})</script>");
        if(await Task.WhenAny(result.Task,Task.Delay(18000))!=result.Task)throw new TimeoutException("message timeout");
        await result.Task;
        if(Visible || gotStatus)throw new InvalidOperationException("test must stay hidden");
    }
}
internal static class OwnerSurfaceLab {
 internal static string LastStep="created";
 static TaskCompletionSource<bool> loaded=new TaskCompletionSource<bool>();
 static WebView2 page;
 static int pages,unexpected;
 const string Start="https://c3.account.orbit.invalid/longPolling/login?synthetic=1";
 const string Middle="https://account.orbit.invalid/pass/serviceLogin?synthetic=1";
 const string End="https://account.orbit.invalid/fe/service/login?synthetic=1";
 internal static void Guard(CoreWebView2 core,WebView2 view){
    page=view;
    core.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
    core.WebResourceRequested+=(s,e)=>{
        bool first=e.Request.Uri==Start, second=e.Request.Uri==Middle, last=e.Request.Uri==End;
        bool allowed=(first || second || last) && e.Request.Method=="GET" && e.ResourceContext==CoreWebView2WebResourceContext.Document;
        if(allowed)pages++;
        else if(e.ResourceContext==CoreWebView2WebResourceContext.Document)unexpected++;
        string body=(allowed&&last)?"<!doctype html><html><head><title>Local test</title><style>body{margin:0;background:#fafafa}#card{position:absolute;inset:20% 20% 20% 20%}</style></head><body><div id=card></div><script>document.getElementById('card').style.backgroundColor='#006755'</script></body></html>":"";
        string headers="Cache-Control: no-store\r\nContent-Type: text/html; charset=utf-8\r\n"+(last?"":allowed?"Location: "+(first?Middle:End)+"\r\n":"");
        e.Response=core.Environment.CreateWebResourceResponse(new MemoryStream(Encoding.UTF8.GetBytes(body)),allowed?(last?200:302):403,allowed?(last?"OK":"Found"):"Forbidden",headers);
    };
    core.NavigationCompleted+=(s,e)=>{if(e.IsSuccess && core.Source==End)loaded.TrySetResult(true);};
 }
 static void Need(bool b,string stage){if(!b)throw new InvalidOperationException(stage);}
 static object Call(OwnerWindow w,string name,params object[] values){
   return typeof(OwnerWindow).GetMethod(name,BindingFlags.NonPublic|BindingFlags.Instance).Invoke(w,values);
 }
 static async Task Run(){
    using(var host=new FixtureHost()){await host.Test();}
 }
 static async Task CheckPaint(CoreWebView2 browser){
    // Only .invalid pages supplied by Guard() are ever captured. Nothing
    // from a real account or user profile can reach this test harness.
    Need(browser.Source==End && pages==3 && unexpected==0,"fixture host");
    for(int attempt=0;attempt<10;attempt++){
        await Task.Delay(95);
        using(var output=new MemoryStream()){
            LastStep="synthetic capture";
            await browser.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,output);
            output.Position=0;
            using(var picture=new Bitmap(output)){
                int x=picture.Width/2,y=picture.Height/2;
                var center=picture.GetPixel(x,y);
                var border=picture.GetPixel(5,5);
                if(x>=275 && y>=185 && center.R<30 && Math.Abs(center.G-103)<12 &&
                   Math.Abs(center.B-85)<12 && border.R>220 && border.G>220 && border.B>220){
                    Console.WriteLine("painted offline login card: "+picture.Width+"x"+picture.Height);
                    return;
                }
            }
        }
    }
    throw new InvalidOperationException("no color from scripted document");
 }
 internal static async Task Open(){
    using(var w=new OwnerWindow("","1234567812345678",true)){
       string progress="";
       var steps=new System.Collections.Generic.List<string>();
       w.Progress=value=>{steps.Add(value);LastStep=progress=value;};
       w.Opacity=0;
       w.StartPosition=FormStartPosition.Manual;
       w.Location=new Point(SystemInformation.VirtualScreen.Left-2800,SystemInformation.VirtualScreen.Top-2300);
       w.Enabled=false;
       w.Show();
       var handle=w.Handle;
       var stage=typeof(OwnerWindow).GetField("stage",BindingFlags.NonPublic|BindingFlags.Instance).GetValue(w) as Panel;
       var child=stage.Handle;
       Need(w.Visible && w.Opacity==0 && !w.ContainsFocus && w.Result==null,"offscreen");
       var displaying=(Task)Call(w,"DisplayPage",Start);
       Need(progress=="准备窗口" && !stage.Controls[0].IsDisposed,"visible loading hint");
       await displaying;
       Need(page!=null,"page created");
       await Task.WhenAny(loaded.Task,Task.Delay(10000));
       Need(loaded.Task.IsCompleted && loaded.Task.Result && pages==3 && unexpected==0,"three local documents");
       var web=page.CoreWebView2;
       var s=web.Settings;
       Need(web.Profile.IsInPrivateModeEnabled,"private");
       Need(!s.AreHostObjectsAllowed && !s.IsWebMessageEnabled && !s.IsPasswordAutosaveEnabled && !s.IsGeneralAutofillEnabled && !s.AreDevToolsEnabled,"isolated");
       Need(w.Result==null && w.Opacity==0 && !w.ContainsFocus && progress=="网页就绪","no auto success");
       Need(steps.Contains("加载网页") && page.Visible && stage.Controls.Count==1,"visible after startup");
       await CheckPaint(web);
       Call(w,"ShowReview","01AF");
       Need(progress=="已核对" && page.IsDisposed && w.Result!=null && true.Equals(w.Result["account_match"]) && w.Result.Count==2,"close private surface");
       Console.WriteLine("PASS synthetic WebView2 302 > 302 > 200 + pixels, private profile, no bridge, no automatic completion, disposed after review");
    }
 }
 [System.Runtime.InteropServices.DllImport("user32.dll")]static extern bool SetProcessDPIAware();
 [STAThread] static int Main(){
    SetProcessDPIAware();
    Console.OutputEncoding=new UTF8Encoding(false);
    int result=9;
    Application.EnableVisualStyles();
    var t=new Timer{Interval=35000};
    t.Tick+=(s,e)=>{t.Stop();Application.ExitThread();};
    t.Start();
    EventHandler h=null;
    h=async(s,e)=>{
        Application.Idle-=h;
        try{await Run();result=0;}
        catch(Exception ex){
          Console.WriteLine("FAIL "+ex.GetType().Name+" "+ex.Message+" "+ex.StackTrace);
          while(ex.InnerException!=null){ex=ex.InnerException;Console.WriteLine(ex.GetType().Name+" "+ex.Message);}
          result=1;
        }
        finally{t.Stop();Application.ExitThread();}
    };
    Application.Idle+=h;
    Application.Run();
    return result;
 }
}
