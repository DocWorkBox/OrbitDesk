using System;
using System.IO;
using System.Drawing;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

// Only visibility signals are shared with the desktop UI.
// Call controls use the private parent/child pipe. No global shortcuts or input hooks.
class DotVoice:Form {
    readonly WebView2 view=new WebView2();
    readonly string url,script;
    readonly string identity,chosen;
    string confirmedPath,readyPath;
    bool AllowedTarget(string address){
        return DotProfile.Conversation(address) && (url=="https://chatgpt.com/dots" || DotProfile.DotUrl(address)==url);
    }
    readonly NotifyIcon tray=new NotifyIcon();
    readonly ToolStripMenuItem callItem=new ToolStripMenuItem("呼叫已绑定的 Dot"){Enabled=false};
    readonly bool panelOnly,verifyOnly;
    readonly string displayName;
    EventWaitHandle show;
    CallPanel panel;
    readonly System.Windows.Forms.Timer controlTimer=new System.Windows.Forms.Timer();
    bool requested;
    CoreWebView2 web;
    readonly System.Diagnostics.Stopwatch clock=System.Diagnostics.Stopwatch.StartNew();
    DotMediaGate gate;
    long revision;
    readonly DotNavigation navigation=new DotNavigation();
    bool loaded {get{return navigation.Loaded;}}
    bool dialed,closing,finalizing;
    static readonly string root=AppDomain.CurrentDomain.BaseDirectory;
    const string origin="https://chatgpt.com";
    protected override bool ShowWithoutActivation { get{return true;} }
    protected override CreateParams CreateParams{
        get {var cp=base.CreateParams;cp.ExStyle|=0x08000000|0x80|0x20;return cp;}
    }
    static void Send(string s){Console.Out.WriteLine(s);Console.Out.Flush();}
    string ReadJs(string name){return File.ReadAllText(Path.Combine(root,name),Encoding.UTF8);}
    void ShowPanel(){
        if(closing || IsDisposed)return;
        if(panel==null || panel.IsDisposed){
            panel=new CallPanel(displayName,DockTarget.Suffix,panelOnly,()=>Request(true),
                ()=>{if(!closing && !IsDisposed)BeginInvoke((Action)Close);});
        }
        panel.RefreshState(callItem.Enabled,requested,dialed);
        if(!panel.Visible)panel.Show();
        else if(panel.WindowState==FormWindowState.Minimized)panel.WindowState=FormWindowState.Normal;
        else panel.BringToFront();
    }
    void Request(bool fromPanel){
        if(!loaded || closing || dialed || requested || !callItem.Enabled || (!fromPanel && panelOnly))return;
        requested=true;callItem.Enabled=false;
        if(panel!=null && !panel.IsDisposed)panel.RefreshState(false,true,false);
        Send(fromPanel?"PANEL_CALL":"TRAY_CALL");
    }
    async Task ApplyPermission(bool allow){
        if(verifyOnly){
            // No profile writes or media grants are possible in the check mode.
            if(allow)throw new InvalidOperationException();
            foreach(var setting in await web.Profile.GetNonDefaultPermissionSettingsAsync()){
                if(setting.PermissionState==CoreWebView2PermissionState.Allow &&
                   (setting.PermissionKind==CoreWebView2PermissionKind.Microphone ||
                    setting.PermissionKind==CoreWebView2PermissionKind.Camera))
                    throw new InvalidOperationException();
            }
            return;
        }
        await web.Profile.SetPermissionStateAsync(CoreWebView2PermissionKind.Microphone,origin,
            allow?CoreWebView2PermissionState.Allow:CoreWebView2PermissionState.Default);
    }
    sealed class MenuPalette:ProfessionalColorTable {
        public override Color ToolStripDropDownBackground{get{return Night.Card;}}
        public override Color MenuBorder{get{return Night.Line;}}
        public override Color MenuItemSelected{get{return Night.Field;}}
        public override Color MenuItemBorder{get{return Night.Field;}}
        public override Color MenuItemSelectedGradientBegin{get{return Night.Field;}}
        public override Color MenuItemSelectedGradientEnd{get{return Night.Field;}}
        public override Color SeparatorDark{get{return Night.Line;}}
        public override Color SeparatorLight{get{return Night.Line;}}
    }
    internal static ContextMenuStrip ControlMenu(bool single,ToolStripMenuItem request,Action openDesktop,Action openPanel,Action end,Action stop){
        var menu=new ContextMenuStrip{ShowImageMargin=false,ShowCheckMargin=false,Font=Night.Type(),BackColor=Night.Card,ForeColor=Night.Ink};
        if(!Night.Contrast)menu.Renderer=new ToolStripProfessionalRenderer(new MenuPalette());
        menu.Padding=new Padding(Night.Px(4),Night.Px(8),Night.Px(4),Night.Px(2));
        menu.Items.Add("打开星眸桌搭",null,(o,e)=>openDesktop()).Name="desktop";
        menu.Items.Add("打开通话面板",null,(o,e)=>openPanel()).Name="panel";
        if(!single)menu.Items.Add(request);
        menu.Items.Add("挂断当前 Dot 通话",null,(o,e)=>end()).Name="hangup";
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(single?"结束单次通话":"停止通话待机",null,(o,e)=>stop());
        foreach(ToolStripItem item in menu.Items)if(item is ToolStripMenuItem){
            item.ForeColor=Night.Ink;item.Padding=new Padding(Night.Px(12),Night.Px(8),Night.Px(18),Night.Px(8));
        }
        return menu;
    }
    DotVoice(string address,string nickname,bool once,bool check) {
        verifyOnly=check;
        panelOnly=once;
        displayName=nickname;
        chosen=DotProfile.Argument(nickname);
        url=address;
        script=ReadJs("dot-session.js");
        identity=ReadJs("identity.js");
        Text="Orbit Desk · Dot";FormBorderStyle=FormBorderStyle.None;
        ShowInTaskbar=false;StartPosition=FormStartPosition.Manual;
        Bounds=new Rectangle(SystemInformation.VirtualScreen.Left-1400,SystemInformation.VirtualScreen.Top-1100,1160,860);
        Opacity=0;
        view.Dock=DockStyle.Fill;Controls.Add(view);
        Night.Apply(this);
        var trayIcon=Night.Brand(SystemInformation.SmallIconSize.Width);
        tray.Text="星眸桌搭 · 正在检查设备";tray.Icon=trayIcon??Icon;
        callItem.Click+=(o,e)=>Request(false);
        Action openDesktop=()=>{
            if(closing || IsDisposed || verifyOnly)return;
            if(!DesktopEntry.Open(root))
                tray.ShowBalloonTip(4000,"星眸桌搭","无法打开主界面。请从完整的星眸桌搭目录运行 OrbitDesk.exe。",ToolTipIcon.Warning);
        };
        var entry=new DesktopEntry(openDesktop);
        var menu=ControlMenu(panelOnly,callItem,openDesktop,ShowPanel,()=>{if(dialed)Close();},()=>{
            if(panelOnly){Close();return;}
            string dir=Path.GetFullPath(Path.Combine(root,"..","standby-state"));
            if(Environment.GetEnvironmentVariable("ORBIT_PACKAGED")=="1")
                dir=OrbitFolders.User("standby-state");
            Directory.CreateDirectory(dir); File.WriteAllText(Path.Combine(dir,"disabled"),"");
            Close();
        });
        var hangupItem=menu.Items["hangup"];
        menu.Opening+=(sender,e)=>hangupItem.Enabled=dialed;
        tray.ContextMenuStrip=menu;
        tray.MouseUp+=(o,e)=>entry.Pressed(e.Button,clock.ElapsedMilliseconds);
        FormClosed+=(o,e)=>{
            closing=true;controlTimer.Stop();controlTimer.Dispose();
            if(show!=null)show.Dispose();
            if(panel!=null && !panel.IsDisposed)panel.Dispose();
            tray.Visible=false;tray.Dispose();menu.Dispose();
            if(trayIcon!=null)trayIcon.Dispose();
        };
        Shown+=async(o,e)=>{
            try{
                if(!verifyOnly)show=PanelSignal.Listen();
                if(show!=null){
                    controlTimer.Interval=200;
                    controlTimer.Tick+=(sender,a)=>{if(!closing && show.WaitOne(0))ShowPanel();};
                    controlTimer.Start();
                }
                if(panelOnly)ShowPanel();
                web=await DotProfile.Init(view,false);
                if(closing || IsDisposed)return;
                gate=new DotMediaGate(ApplyPermission,Run,()=>!closing && loaded && AllowedTarget(web.Source)?revision:-1,
                    ()=>clock.ElapsedMilliseconds);
                web.PermissionRequested+=(sender,a)=>{
                    Uri u;
                    bool ok=!verifyOnly && a.PermissionKind==CoreWebView2PermissionKind.Microphone && gate.Granted &&
                        Uri.TryCreate(a.Uri,UriKind.Absolute,out u) && u.GetLeftPart(UriPartial.Authority)==origin &&
                        AllowedTarget(web.Source);
                    a.SavesInProfile=false;
                    a.State=ok?CoreWebView2PermissionState.Allow:CoreWebView2PermissionState.Deny;
                };
                web.NavigationStarting+=(sender,a)=>{
                    callItem.Enabled=false;
                    if(panel!=null && !panel.IsDisposed)panel.RefreshState(false,requested,dialed);
                    web.IsMuted=true;
                    navigation.Start(a.NavigationId);++revision;
                    if(!AllowedTarget(a.Uri) || gate.Selected || dialed || closing){
                        navigation.Invalidate();a.Cancel=true;Send("LOGIN_REQUIRED");BeginInvoke((Action)Close);
                    }
                };
                web.SourceChanged+=(sender,a)=>{
                    if(readyPath==null)++revision;
                    if(!AllowedTarget(web.Source) || (readyPath!=null && new Uri(web.Source).AbsolutePath!=readyPath)){
                        ++revision;navigation.Invalidate();
                        web.IsMuted=true;callItem.Enabled=false;
                        if(!closing)BeginInvoke((Action)Close);
                    }
                };
                web.NavigationCompleted+=(sender,a)=>{
                    navigation.Complete(a.NavigationId,a.IsSuccess,!closing && AllowedTarget(web.Source),
                        a.HttpStatusCode,a.WebErrorStatus.ToString());
                };
                web.ProcessFailed+=(sender,a)=>{if(!closing)BeginInvoke((Action)Close);};
                if(!DockTarget.Valid)throw new InvalidOperationException();
                await web.AddScriptToExecuteOnDocumentCreatedAsync(ReadJs("dock.js").Replace("__ORBIT_DOCK_SUFFIX__",DockTarget.Suffix));
                // Reset interrupted permissions before loading any page. The
                // gate allows one activation only after a fresh local trigger.
                if(closing || IsDisposed)return;
                await gate.Initialize();
                if(closing || IsDisposed)return;
                web.Navigate(url);
                if(!verifyOnly)tray.Visible=true;
                Send("VIEW "+web.BrowserProcessId);
                await Commands();
            }catch(Exception ex){if(!closing){Send("HOST_ERROR_"+ex.GetType().Name);Close();}}
        };
    }
    protected override async void OnFormClosing(FormClosingEventArgs e) {
        if(!finalizing && web!=null){
            e.Cancel=true;
            if(closing)return;
            closing=true;controlTimer.Stop();callItem.Enabled=false;
            if(panel!=null && !panel.IsDisposed)panel.Hide();
            try{web.IsMuted=true;}catch{}
            // Permission reset must be started even on a broken renderer.
            Task revoke=gate==null?Task.FromResult(true):gate.Close();
            try{
                Task stop=loaded?Run("STOP"):Task.FromResult("ENDED");
                var cleanup=Task.WhenAll(revoke,stop);
                if(await Task.WhenAny(cleanup,Task.Delay(2000))==cleanup)await cleanup;
            }catch{}
            finalizing=true;
            if(!IsDisposed)BeginInvoke((Action)Close);
            return;
        }
        base.OnFormClosing(e);
    }
    async Task<string> Run(string name) {
        if(verifyOnly && name!="CHECK" && name!="STOP")return "INVALID_STATE";
        if(!loaded || web==null || !AllowedTarget(web.Source))return "NOT_LOADED";
        var path=new Uri(web.Source).AbsolutePath;
        if(name!="STOP" && readyPath!=null && path!=readyPath)return "DIFFERENT_PAGE";
        if(name=="DIAL" && readyPath==null)return "NOT_LOADED";
        if(name=="DIAL")confirmedPath=path;
        if(name=="LIVE" && path!=confirmedPath)return "DIFFERENT_PAGE";
        var clean=Convert.ToBase64String(Encoding.ASCII.GetBytes(path.TrimEnd('/')));
        // Header verification and activation share one script execution, even
        // if the site swaps contacts without changing the address.
        var result=await web.ExecuteScriptAsync(script+"('"+name+"',atob('"+clean+"'),"+chosen+",\n"+identity+"\n)");
        if(result==null || !Regex.IsMatch(result,"^\"[A-Z_]{2,30}\"$"))return "INVALID_STATE";
        var code=result.Trim('"');
        if(name!="STOP" && (closing || !loaded || !AllowedTarget(web.Source) ||
                              path!=new Uri(web.Source).AbsolutePath))return "DIFFERENT_PAGE";
        return code;
    }
    async Task Commands() {
        bool held=false;
        while(!closing) {
            string msg=await Task.Run(()=>Console.In.ReadLine());
            if(closing)return;
            if(msg==null || msg=="STOP" || (verifyOnly && msg!="STANDBY")){Close();return;}
            if((msg=="LOCAL_HOLD" || msg=="LOCAL_RESUME") && !dialed && !panelOnly && !verifyOnly){
                // A local check never requests a permission, navigation or script.
                bool hold=msg=="LOCAL_HOLD";
                if(hold==held || !gate.Selected || gate.Granted || !loaded || !AllowedTarget(web.Source) ||
                   readyPath==null || readyPath!=new Uri(web.Source).AbsolutePath){
                    Send("STALE");Close();return;
                }
                held=hold;
                requested=false;
                callItem.Enabled=!held;
                tray.Text=held?"星眸桌搭 · 本地测试中":"星眸桌搭 · 单击打开，右键呼叫 Dot";
                if(panel!=null && !panel.IsDisposed)panel.RefreshState(!held,false,false);
                Send(held?"HELD":"RESUMED");
                continue;
            }
            if(held){Close();return;}
            if(msg=="RENEW" && !requested && !dialed && !panelOnly && !verifyOnly){
                web.IsMuted=true;
                callItem.Enabled=false;
                var previous=readyPath;
                var renewed=await gate.RenewIdle();
                if(closing)return;
                if(renewed==null || !loaded || !AllowedTarget(web.Source) || previous==null ||
                   previous!=new Uri(web.Source).AbsolutePath){
                    Send("RELOAD");Close();return;
                }
                gate=renewed;
                confirmedPath=null;
                tray.Text="Dot · 正在刷新待机";
                if(panel!=null&&!panel.IsDisposed)panel.RefreshState(false,false,false);
                Send("RENEWED");
                continue;
            }
            if(msg=="CAPTURE_STATE" && dialed && gate.Granted && !closing){
                var capture=await Run("CAPTURE_STATE");
                switch(capture){
                  case "NOT_ASKED":case "PENDING":case "OPENED":case "DENIED":
                  case "MISSING":case "BUSY":case "FAILED":Send(capture);break;
                  default:Send("UNKNOWN");break;
                }
                continue;
            }
            if(msg=="RELEASE" && dialed && !panelOnly && !verifyOnly){
                // One-way close of the old gate, even if the same page can stay warm.
                web.IsMuted=true;
                callItem.Enabled=false;
                var path=confirmedPath;
                var fresh=await gate.HandBack(true);
                if(closing)return;
                if(fresh==null || !loaded || !AllowedTarget(web.Source) || path==null ||
                   path!=readyPath || path!=new Uri(web.Source).AbsolutePath){
                    Send("RELOAD");Close();return;
                }
                gate=fresh;
                requested=dialed=false;
                confirmedPath=null;
                tray.Text="Dot · 正在恢复待机";
                if(panel!=null && !panel.IsDisposed)panel.RefreshState(false,false,false);
                // Keep only an idle document with zero input tracks, silent
                // graphs and a new gate without a microphone grant.
                if(await Run("PARKED")!="CLEAN" || gate.Selected || gate.Granted ||
                   closing || !loaded || !AllowedTarget(web.Source) ||
                   readyPath!=new Uri(web.Source).AbsolutePath){
                    Send("RELOAD");Close();return;
                }
                Send("RELEASED");
                continue;
            }
            if(!Regex.IsMatch(msg,@"^(STANDBY|PROBE|PREPARE|DIAL|LIVE)$") || (dialed && msg!="LIVE")){Close();return;}
            if(msg=="PREPARE"){requested=true;callItem.Enabled=false;}
            bool standby=msg=="STANDBY" && !gate.Selected && !requested && !dialed;
            string reply=standby && navigation.Untrusted ? "PAGE_CERTIFICATE" :
                standby && !verifyOnly && !panelOnly && navigation.Retryable ? "PAGE_NETWORK" : await gate.Command(msg);
            if(closing)return;
            if(msg=="STANDBY" && reply=="READY")readyPath=new Uri(web.Source).AbsolutePath;
            if(msg=="DIAL" && reply=="DIALING" && gate.Granted && AllowedTarget(web.Source) && confirmedPath==new Uri(web.Source).AbsolutePath){
                dialed=true;
                web.IsMuted=false;
                tray.Text="星眸桌搭 · Dot 通话中，右键可挂断";
            }
            callItem.Enabled=!verifyOnly && msg=="STANDBY" && reply=="READY" && !requested && !dialed;
            if(callItem.Enabled)tray.Text=panelOnly?"星眸桌搭 · 单击打开主界面":"星眸桌搭 · 单击打开，右键呼叫 Dot";
            if(panel!=null && !panel.IsDisposed){
                if(msg!="LIVE")panel.RefreshState(callItem.Enabled,requested,dialed);
                if(reply=="CALL_UI")panel.MarkInterface();
            }
            Send(reply);
        }
    }
    [STAThread] static int Main(string[] args){
        if(args.Length!=1)return 2;
        if(!OrbitFolders.Ready())return 17;
        if(args[0]=="--self-test")return DotProfile.Test() && CallPanel.Test(null)?0:3;
        if(args[0]=="--render-panel"){
            var folder=Environment.GetEnvironmentVariable("ORBIT_TEST_DIR");
            if(String.IsNullOrEmpty(folder) || !Directory.Exists(folder))return 2;
            Application.EnableVisualStyles();
            return CallPanel.Test(Path.Combine(folder,"DotPanel-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".png"))?0:3;
        }
        bool once=args[0]=="--panel",check=args[0]=="--verify-standby";
        if((!once && !check && args[0]!="--station") || !Console.IsInputRedirected || !Console.IsOutputRedirected)return 2;
        bool owner,setup;
        using(var guard=new Mutex(true,@"Local\OrbitDotVoiceV1",out owner))
        using(var other=new Mutex(true,@"Local\OrbitDotSetupV3",out setup)){
            if(!owner || !setup)return 4;
            try{
                string nickname;var address=DotProfile.Load(out nickname);if(address==null)return 5;
                Application.EnableVisualStyles();
                Application.Run(new DotVoice(address,nickname,once,check));
            }catch{return 6;}
        }
        return 0;
    }
}
