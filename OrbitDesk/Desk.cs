using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Drawing;
using System.Diagnostics;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Win32;
using Map=System.Collections.Generic.Dictionary<string,object>;

sealed partial class Desk: Form {
    const string Home="https://orbit.local/index.html";
    static readonly string Root=AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Worker=Path.Combine(Root,"engine","OrbitWorker.exe");
    static BandVault Vault {get{return new BandVault(OrbitFolders.User("BandGrants"),OrbitFolders.User("direct"));}}
    static readonly string[] Allowed={"scan","status","nearby","cancelNearby","bandHistory","dockHistory","settings","setupDot","inspectDot","start","stop","hangup","importBand","ownerBand","pairLocalBand","checkBand","installBand","openBand",
        "listPhones","linkPhone","showControl","savePhoneKit","saveBandKit","codexPlugin","codexPluginAdd","codexPluginRemove",
        "docTeaching","docHomepage","saveRelease","checkRelease","autoRelease","showReleases","releaseInfo","installDesktop","cancelDesktop","desktopRendered","settingsBluetooth","settingsMicrophone","settingsSound","checkAccess","listNewSpeakers","pairNewSpeaker",
        "catalog","choose","frames","importPack","prompt","verifyPackage","exportDiagnostics",
        "linkBand","unlinkBand","sendFace","testFaces","cancelFaces","setMotion","bandAuto","updateBand","forgetBand","unbindDot","reconnect","listDocks","selectDock","verifyDesktop","codexConfig","testWord","cancelWord","testKey","cancelKey",
        "syncPack","cancelSync"};
    static readonly UTF8Encoding Utf8=new UTF8Encoding(false);
    readonly WebView2 browser=new WebView2();
    readonly SemaphoreSlim queue=new SemaphoreSlim(3,3);
    readonly SpeakerFlow speakerFlow;
    readonly System.Windows.Forms.Timer speakerExpiry=new System.Windows.Forms.Timer();
    bool ActivePairWindow(){
        return !probe && !IsDisposed && Visible && WindowState!=FormWindowState.Minimized && (ContainsFocus || ActiveForm==this);
    }
    bool busy,uploading,checkingRelease;
    readonly bool probe,bandSettings,quietWindow;
    bool exampleDesktop;
    readonly string snapshotPath;
    int resultCode=1;
    bool gotStatus;
    bool exampleSweep,exampleBand;
    readonly System.Windows.Forms.Timer deadline=new System.Windows.Forms.Timer();
    protected override bool ShowWithoutActivation {get{return probe || bandSettings || quietWindow;}}
    static JavaScriptSerializer Json(){return new JavaScriptSerializer{MaxJsonLength=8*1024*1024,RecursionLimit=20};}
    static string TextOf(Map d,string k){return d.ContainsKey(k)?(d[k] as string??""):"";}
    static Map Error(string code){return new Map{{"ok",false},{"error",code}};}
    static bool Ok(Map d){return d!=null && d.ContainsKey("ok") && true.Equals(d["ok"]);}
    static bool IsUpload(string action){
        return action=="installBand" || action=="updateBand";
    }
    static Map ToWorker(string action,Map args,Action<int,int> meter=null){
        // connectBand is available only after a native dialog approves the combined action.
        if(action!="connectBand" && action!="resumeBand" && !Array.Exists(Allowed,a=>a==action))return Error("UNKNOWN_ACTION");
        bool transfer=IsUpload(action);
        var cmd=new ProcessStartInfo(Worker,transfer?"--request-progress":"--request"){
            WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,
            StandardOutputEncoding=Utf8,StandardErrorEncoding=Utf8,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true
        };
        using(var child=Process.Start(cmd)) {
            var output=child.StandardOutput.ReadToEndAsync();
            Task err=transfer?UploadPipe.Drain(child.StandardError,meter):(Task)child.StandardError.ReadToEndAsync();
            byte[] buf=Utf8.GetBytes(Json().Serialize(new {action=action,args=args})+"\n");
            try{child.StandardInput.BaseStream.Write(buf,0,buf.Length);child.StandardInput.Close();}
            finally {Array.Clear(buf,0,buf.Length);args.Remove("auth_key");}
            bool pluginChange=action=="codexPluginAdd" || action=="codexPluginRemove";
            if(!child.WaitForExit(transfer?600000:pluginChange?150000:(action=="resumeBand" || action=="connectBand")?118000:action=="pairLocalBand"?110000:(action=="checkBand"||action=="connectBand"||action=="openBand"||action=="linkBand"||action=="linkPhone"||action=="reconnect"||action=="inspectDot")?70000:20000)){
                if(!transfer && !pluginChange)try{child.Kill();}catch{}
                return Error("TIMEOUT");
            }
            if(!Task.WaitAll(new Task[]{output,err},2500)||child.ExitCode!=0)return Error("WORKER_FAILED");
            return Json().Deserialize<Map>(output.Result);
        }
    }
    // This command is available only to the native client. It never accepts
    // an address, a credential, an install request, or an arbitrary launch.
    static bool OtherManager(){
        foreach(var name in new[]{"AstroBox","AstroBoxV2","AstroBox-Next"}){
            foreach(var process in Process.GetProcessesByName(name))using(process){
                if(!process.HasExited)return true;
            }
        }
        return false;
    }
    static Map ResumeSaved(string selected,bool observeOnly,bool automatic,Map previous=null){
        bool first;
        using(var gate=new Mutex(true,JoinKey,out first)){
            if(!first)return Error("BUSY");
            try{
                var vault=Vault;
                var target=selected??vault.SingleReady();
                if(String.IsNullOrEmpty(target) || !vault.Ready(target))return Error("SELECT_DEVICE");
                if(OtherManager())return Error("OTHER_MANAGER");
                if(automatic && (vault.SingleReady()!=target || BandPaused()))return Error("CANCELLED");
                if(automatic && !RunningDesk())return Error("CANCELLED");
                // resumeBand checks the exclusive session lock and the saved
                // target again. Do not launch another full device/audio survey
                // before the owner can see the connection prompt.
                if(automatic && (!BandRecovery.SameAttempt(previous,DirectRecord(),observeOnly) ||
                   vault.SingleReady()!=target || BandPaused() ||
                   vault.Preference(target)!=(observeOnly?"wait":"follow") || !RunningDesk()))return Error("CANCELLED");
                if(!vault.Ready(target) || OtherManager())return Error("DEVICE_CHANGED");
                var credential=BandVault.WithLocation(target,vault.Read(target));
                if(credential==null || credential.Length<45)return Error("DEVICE_NOT_FOUND");
                var request=new Map{{"device_id",target},{"auth_key",credential},{"confirmed",true}};
                if(observeOnly)request["observe_only"]=true;
                try{return ToWorker("resumeBand",request);}
                finally{request.Remove("auth_key");credential=null;}
            }catch{return Error("SAVED_AUTH_UNAVAILABLE");}
            finally{gate.ReleaseMutex();}
        }
    }
    static string DirectFile(string leaf){return Path.Combine(OrbitFolders.User("direct"),leaf);}
    static bool BandPaused(){return File.Exists(DirectFile("stop"));}
    static bool Flag(Map row,string key){return row.ContainsKey(key) && true.Equals(row[key]);}
    static bool CanRestore(Map link){
        return link!=null && link.ContainsKey("running") && false.Equals(link["running"]) &&
            BandRecovery.Allow(TextOf(link,"route"),false,TextOf(link,"end"),TextOf(link,"error"),Flag(link,"observe_only"),BandRecovery.HadReceipt(link));
    }
    const string AutoHost=@"Local\OrbitDesk-BandWatch";
    const string RadioJob=@"Local\OrbitDesk-BandRadioJob";
    const string JoinKey=@"Local\OrbitDesk-BandJoin";
    static bool Present(string name){
        Mutex m;
        try{
            if(!Mutex.TryOpenExisting(name,out m))return false;
            m.Dispose();return true;
        }catch{return false;}
    }
    static bool RunningDesk(){
        if(Present(@"Local\OrbitDeskV1"))return true;
        string root=OrbitFolders.User("standby-state");
        if(File.Exists(Path.Combine(root,"disabled")))return false;
        var age=(DateTime.UtcNow-File.GetLastWriteTimeUtc(Path.Combine(root,"status.json"))).TotalSeconds;
        return age>=-1 && age<29;
    }
    static readonly string WatchVersion=AutoHost+"-"+typeof(Desk).Assembly.ManifestModule.ModuleVersionId.ToString("N");
    const string WatchRetire=AutoHost+"-Retire";
    static void StartBandWatch(){
        if(PhoneKit.Included || Present(WatchVersion))return;
        if(Present(AutoHost)){
            // A portable update can leave the previous watcher in the tray.
            // Ask it to leave its loop after any current operation. Never stop
            // the actual link, access another profile or kill an old process.
            try{
                using(var signal=EventWaitHandle.OpenExisting(WatchRetire)){
                    if(Present(WatchVersion))return;
                    signal.Set();
                }
                Task.Run(()=>{
                    for(int i=0;i<480 && Present(AutoHost);i++)Thread.Sleep(250);
                    if(!Present(AutoHost) && RunningDesk())LaunchBandWatch();
                });
            }catch(WaitHandleCannotBeOpenedException){}catch(UnauthorizedAccessException){}
            return;
        }
        LaunchBandWatch();
    }
    static void LaunchBandWatch(){
        try{
            using(Process.Start(new ProcessStartInfo(Application.ExecutablePath,"--watch-band"){
                WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden
            })){}
        }catch{/* The owner can always use the manual link button. */}
    }
    static Map DirectRecord(){
        var path=DirectFile("health.json");
        if(!File.Exists(path))return new Map();
        var info=new FileInfo(path);
        if(info.Length<2 || info.Length>65536 || (info.Attributes&FileAttributes.ReparsePoint)!=0)return new Map();
        using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
        using(var reader=new StreamReader(stream,Utf8)){
            var row=Json().Deserialize<Map>(reader.ReadToEnd());
            return row??new Map();
        }
    }
    static Map BandPreference(Map link){
        var vault=Vault;
        string id=vault.SingleReady();
        var mode=id==null?null:vault.Preference(id);
        bool enabled=mode=="follow" || mode=="wait";
        bool connecting=Present(JoinKey) && !Flag(link,"running");
        bool paused=enabled && !Flag(link,"running") && (BandPaused() || !CanRestore(link));
        bool waiting=enabled && !paused && !Flag(link,"running") && !connecting;
        return new Map{{"eligible",id!=null && !PhoneKit.Included},{"enabled",enabled},{"paused",paused},
            {"connecting",connecting},{"waiting",waiting},{"service",Present(AutoHost)}};
    }
    // The existing grant confirms the owner. Only a live app receipt for
    // that same profile enables future automatic sessions. A check, an
    // install or a rejected login cannot opt a band in.
    static bool FollowLive(string target){
        var current=ToWorker("status",new Map());
        if(!Ok(current))return false;
        var band=(Map)current["band"];
        var link=(Map)band["link"];
        if(!Flag(link,"running") || !Flag(link,"fresh") || TextOf(link,"state")!="ACK" ||
           TextOf(link,"route")!="direct" || TextOf(link,"reported_face")=="")return false;
        foreach(Map row in (System.Collections.IEnumerable)band["devices"]){
            if(TextOf(row,"device_id")!=target || !Flag(row,"live_session"))continue;
            var vault=Vault;
            if(vault.SingleReady()!=target || BandPaused())return false;
            var mode=vault.Preference(target);
            if(mode=="off")return false;
            string next=Flag(link,"observe_only")?"wait":"follow";
            if(mode!=next)vault.Preference(target,next);
            return true;
        }
        return false;
    }
    // Only while this desktop or its voice tray is open. No task registration,
    // inquiry, account login, installation, or force-disconnect on this path.
    static int WatchBand(){
        if(PhoneKit.Included)return 0;
        bool first;
        using(var singleton=new Mutex(false,AutoHost,out first)){
            if(!first)return 0;
            using(var version=new Mutex(false,WatchVersion))
            using(var retire=new EventWaitHandle(false,EventResetMode.ManualReset,WatchRetire)){
            var clock=Stopwatch.StartNew();
            var retry=new BandRecovery();
            int missing=0,interval=400;
            while(!retire.WaitOne(interval)){
                interval=2400;
                try{
                    if(!RunningDesk()){if(++missing>=2)return 0;continue;}
                    missing=0;
                    if(Present(RadioJob) || Present(JoinKey) || BandPaused())continue;
                    var vault=Vault;
                    string id=vault.SingleReady();
                    if(id==null)continue;
                    string mode=vault.Preference(id);
                    if(mode=="off")continue;
                    var raw=DirectRecord();
                    double age=(DateTime.UtcNow-File.GetLastWriteTimeUtc(DirectFile("health.json"))).TotalSeconds;
                    string job=retry.Next(raw,mode,age,clock.ElapsedMilliseconds);
                    if(job=="wait"){
                        if(TextOf(raw,"state")=="ERROR" && age>=0 && age<5)interval=450;
                        continue;
                    }
                    bool available;
                    using(var slot=new Mutex(false,RadioJob,out available)){
                        if(!available || !RunningDesk())continue;
                        if(job=="learn"){
                            if(FollowLive(id))retry.Learned(raw);
                            continue;
                        }
                        if(retire.WaitOne(0))return 0;
                        var answer=ResumeSaved(id,mode=="wait",true,raw);
                        retry.Result(BandVault.DirectStart(answer),clock.ElapsedMilliseconds);
                    }
                }catch{retry.Result(false,clock.ElapsedMilliseconds);}
            }
            return 0;
            }
        }
    }
    // Device authorization is entered into a native, owner-bound field. Web content
    // cannot supply or read the secret. Nothing is passed on a command line.
    readonly Dictionary<string,long> enrollment=new Dictionary<string,long>();
    readonly HashSet<string> importable=new HashSet<string>();
    readonly HashSet<string> occupied=new HashSet<string>();
    readonly HashSet<string> existingUsers=new HashSet<string>();
    readonly Stopwatch sessionTime=Stopwatch.StartNew();
    void RememberScan(bool scan,Map band,List<Map> rows){
        importable.Clear();
        occupied.Clear();
        if(scan)enrollment.Clear();
        if(band.ContainsKey("error") && band["error"]!=null){enrollment.Clear();return;}
        foreach(var row in rows){
            var id=TextOf(row,"device_id");
            if(!Regex.IsMatch(id,@"\A[a-f0-9]{16}\z"))continue;
            if(false.Equals(row["saved"]) && false.Equals(row["connected"]))importable.Add(id);
            if(false.Equals(row["saved"]) && true.Equals(row["connected"]))occupied.Add(id);
            if((row.ContainsKey("protected_device") && true.Equals(row["protected_device"])) ||
               !false.Equals(row["paired"]) || !false.Equals(row["connected"]) ||
               !false.Equals(row["remembered"]) || !false.Equals(row["saved"])){
                existingUsers.Add(id);enrollment.Remove(id);
            }
            if(existingUsers.Contains(id))row["protected_device"]=true;
            var change=TextOf(row,"scan_change");
            if(scan && !existingUsers.Contains(id) && (change=="new" || change=="updated"))
                enrollment[id]=sessionTime.ElapsedMilliseconds;
        }
    }
    // Native, user-initiated decisions only. The web surface cannot submit
    // approval. Enter/close/Escape never select the affirmative action by default.
    internal static Form Decision(string action,string value,bool observeOnly){
        string title,verb,summary,detail,note="";
        bool destructive=false;
        switch(action){
            case "pairNewSpeaker":
                title="配对新桌搭";verb="开始配对";summary="小米手环多功能桌搭 "+value;
                detail="请核对蓝牙名称和尾号，确认桌搭已进入音频配对模式。这里只配对音箱，会保留其他设备，不会打开麦克风或发起通话。配对后还需选择通话设备。";
                note="Windows 可能弹出确认或切换默认音频，请先暂停其他媒体。";break;
            case "selectDock":
                title="选择通话设备";verb="使用此桌搭";summary="小米手环多功能桌搭 "+value;
                detail="在这台电脑上记住你的选择。系统默认音频保持不变，通话和麦克风权限会在绑定 Dot 时单独确认。";break;
            case "unbindDot":
                title="解除 Dot 绑定";verb="解除绑定";summary="只断开这台电脑的通话绑定";
                detail="这会保留你的 Dot、聊天记录和 ChatGPT 登录状态。下次使用桌搭通话前需要重新绑定。";
                destructive=true;break;
            case "updateLiveBand":
                title="升级星眸桌宠";verb="升级并联动";
                summary="小米手环 9 NFC  ·  本机标识 "+value;
                detail="V1.0.2 摇晃可触发微笑，可调节动作灵敏度。星眸将使用此电脑上已保存的授权，短暂停止同步，完成后自动恢复联动。若手环停在应用列表，请打开「星眸桌宠」。";
                note="仅升级手环上的同签名桌宠，升级后无法降级。";
                break;
            case "forgetBand":
                title="清除本机授权";verb="清除授权";summary="小米手环 9 NFC  ·  本机标识 "+value;
                detail="只移除此设备在当前 Windows 账号下的授权和回连地址。手环配对和已安装的应用都会保留。";
                note="如果没有其他有效授权，以后可能无法再连接这只手环。";destructive=true;break;
            case "linkPhone":
                title="通过手机联动";verb="打开桌宠";summary="使用所选的 Android 手机";
                detail="打开已安装的星眸桌宠，只发送表情状态和内置套装编号，接收保亮和动画回执。"+(observeOnly?"隐藏后只等手环返回，最多 90 秒。":"意外隐藏 15 秒后可尝试重开。")+"不会安装应用、申请直连授权或传送通话声音。";
                note="在手机或电脑点「结束联动」，或长按手环上的眼睛退出。";break;
            case "syncPack":
                title="同步自定义表情";verb="同步到手环";summary=value;
                detail="将 48 帧图片写入桌宠缓存，最多占用 1 MiB，完成后会回读校验。请让桌宠保持在前台，期间保持蓝牙连接。";
                note="自定义图片会保存在手环上。若再次打开时屏幕变黑，请切回内置表情。";break;
            case "codexPluginAdd":
                title="安装工作表情";verb="确认安装";summary="Codex  ·  orbitdesk-local";
                detail="通过已核验的本机 Codex CLI 注册来源并安装插件，提供 3 个本机 MCP 工具和 6 类工作事件。只传事件名，不传对话、命令或工具内容。请在 Codex 中自行审阅事件。";
                note="如果已手动配置星眸 MCP，请取消，避免重复联动。";break;
            case "codexPluginRemove":
                title="移除工作表情";verb="移除插件";summary="Codex  ·  orbitdesk-local";
                detail="通过本机 Codex CLI 移除插件、专用来源和插件缓存。你生成的本机插件文件、星眸设置和手动配置都会保留。";
                destructive=true;break;
            default:throw new ArgumentException("ACTION");
        }
        var form=new Form{Text="星眸桌搭  ·  "+title,StartPosition=FormStartPosition.CenterParent,
            FormBorderStyle=FormBorderStyle.FixedDialog,ShowInTaskbar=false,AutoScaleMode=AutoScaleMode.None,
            MaximizeBox=false,MinimizeBox=false,Font=Night.Type()};
        Night.Apply(form);
        var heading=new Label{Text=title,Font=Night.Type(16,true),UseMnemonic=false,TextAlign=ContentAlignment.MiddleLeft};
        heading.SetBounds(24,17,440,40);form.Controls.Add(heading);
        Night.Badge(form,479,17,40);
        var card=new Night.Surface();
        form.Controls.Add(card);
        int y=17;
        foreach(var line in new[]{summary,detail,note}){
            if(line.Length==0)continue;
            var label=new Label{Text=line,UseMnemonic=false,AutoSize=false,
                Font=line==summary?Night.Type(11,true):form.Font,
                ForeColor=line==summary?Night.Ink:line==note?Night.Warn:Night.Muted};
            int h=(int)Math.Ceiling(Night.Length(line,label.Font,Night.Px(444))*100.0/Night.Px(100))+3;
            label.SetBounds(18,y,460,h);card.Controls.Add(label);y+=h+8;
        }
        card.SetBounds(24,75,496,y+10);
        int footer=card.Bottom+20;
        var cancel=new Night.Capsule{Text="取消",TabIndex=0,DialogResult=DialogResult.Cancel};
        var confirm=new Night.Capsule(true){Text=verb,TabIndex=1,DialogResult=DialogResult.OK};
        if(destructive && !Night.Contrast)confirm.BackColor=Color.FromArgb(192,49,53);
        cancel.SetBounds(238,footer,126,42);confirm.SetBounds(376,footer,144,42);
        form.ClientSize=new Size(544,footer+64);
        form.Controls.AddRange(new Control[]{cancel,confirm});
        form.CancelButton=cancel;form.ActiveControl=cancel;Night.FinishLayout(form);
        return form;
    }
    bool ConfirmDecision(string action,string value="",bool observeOnly=false){
        using(var notice=Decision(action,value,observeOnly))return notice.ShowDialog(this)==DialogResult.OK;
    }
    bool AuthorizeFirstUse(string id){
        using(var dlg=new Form{Text="全新手环 9 NFC · 本机标识 "+id.Substring(10).ToUpperInvariant(),
              FormBorderStyle=FormBorderStyle.FixedDialog,StartPosition=FormStartPosition.CenterParent,
              MaximizeBox=false,MinimizeBox=false,Font=Font,ClientSize=new Size(566,442)}){
            Night.Apply(dlg);dlg.AutoScaleMode=AutoScaleMode.None;
            var heading=new Label{Text="绑定全新手环",Font=Night.Type(16,true),TextAlign=ContentAlignment.MiddleLeft};
            heading.SetBounds(23,17,410,40);Night.Badge(dlg,502,17,40);
            var card=new Night.Surface();card.SetBounds(24,75,518,153);
            var hint=new Label{Text="仅适用于从未绑定过的全新手环。已有表盘、刚切换连接或曾绑定过账号的手环，请取消。无需切换手环、解绑或重置。"};
            hint.SetBounds(16,16,486,48);
            var steps=new Label{Text="先询问手环支持的绑定方式。如支持本地按键确认，请核对手环上的请求。若要求云端授权，星眸会停止。此操作不会安装或打开桌宠。"};
            steps.ForeColor=Night.Muted;steps.SetBounds(16,74,486,70);
            card.Controls.AddRange(new Control[]{hint,steps});
            var own=new Night.Choice{Text="我已核对目标，确认它是我从未绑定过的全新手环。"};
            own.SetBounds(24,239,518,33);
            var save=new Night.Choice{Text="允许本次配对，并为当前 Windows 用户加密保存设备授权和回连地址。"};
            save.SetBounds(24,276,518,48);
            var note=new Label{Text="若提示清空或解绑，请拒绝。断开后只验证原记录，不重复绑定。"};
            note.ForeColor=Night.Warn;note.SetBounds(24,333,518,39);
            var cancel=new Night.Capsule{Text="取消",DialogResult=DialogResult.Cancel};
            var proceed=new Night.Capsule(true){Text="检查并绑定",DialogResult=DialogResult.OK,Enabled=false};
            cancel.SetBounds(274,379,120,40);proceed.SetBounds(406,379,136,40);
            EventHandler update=(s,e)=>proceed.Enabled=own.Checked && save.Checked;
            own.CheckedChanged+=update;save.CheckedChanged+=update;
            dlg.Controls.AddRange(new Control[]{heading,card,own,save,note,cancel,proceed});
            dlg.CancelButton=cancel;Night.FinishLayout(dlg);
            return dlg.ShowDialog(this)==DialogResult.OK && own.Checked && save.Checked && proceed.Enabled;
        }
    }
    string DeviceConsent(string action,string device,bool saved,bool observeOnly,out bool existing,out bool persist,out bool startAfter) {
        existing=persist=startAfter=false;
        bool handoff=action=="updateLiveBand";
        bool canJoin=(action=="checkBand" || action=="updateBand" || handoff) && !Vault.Pending(device);
        if(handoff){
            if(!saved || !canJoin)return null;
            // An already linked, saved target has no editable switches. The
            // native affirmative action confirms this update only. The worker
            // still checks that the exact running device is unchanged.
            using(var d=Decision("updateLiveBand",device.Substring(10).ToUpperInvariant(),observeOnly)){
                bool approved=d.ShowDialog(this)==DialogResult.OK;
                existing=startAfter=approved;
                return approved?String.Empty:null;
            }
        }
        bool install=action=="installBand",launch=action=="openBand",link=action=="linkBand",update=action=="updateBand";
        using(var d=new Form{Text="小米手环 9 NFC · 本机标识 "+device.Substring(10).ToUpperInvariant(),FormBorderStyle=FormBorderStyle.FixedDialog,
            StartPosition=FormStartPosition.CenterParent,MaximizeBox=false,MinimizeBox=false,Font=Font,ClientSize=new Size(540,canJoin?390:347)}){
            Night.Apply(d);d.AutoScaleMode=AutoScaleMode.None;
            var hint=new Label{Text=install?"仅安装已核验的星眸桌宠 V1.0.2，不会覆盖已安装应用。":launch?"连接此手环并请求打开星眸桌宠。":"验证手环连接并读取桌宠安装状态。"};
            if(link)hint.Text=observeOnly?"验证并启动桌宠。隐藏后等手环返回，最多 90 秒。":"验证并启动桌宠。意外隐藏 15 秒后可尝试重开。";
            if(update)hint.Text="仅升级同签名的桌宠至 V1.0.2，升级后无法降级。";
            var title=new Label{Text="小米手环 9 NFC",Font=Night.Type(15.5f,true),TextAlign=ContentAlignment.MiddleLeft};
            title.SetBounds(23,14,390,38);Night.Badge(d,476,14,40);
            var id=new Label{Text="本机标识  "+device.Substring(10).ToUpperInvariant(),ForeColor=Night.Muted};
            id.SetBounds(25,56,402,25);
            var card=new Night.Surface();
            hint.ForeColor=Night.Accent;
            hint.SetBounds(16,15,460,29);
            var desc=new Label{ForeColor=Night.Muted,UseMnemonic=false};
            desc.SetBounds(16,47,458,46);
            var reuse=new Night.Choice(true){Text="使用此 Windows 账户已保存的授权",Visible=saved,Checked=saved};
            reuse.SetBounds(16,96,458,33);
            var edit=new TextBox{BackColor=Night.Field,ForeColor=Night.Ink,BorderStyle=BorderStyle.None,UseSystemPasswordChar=true,MaxLength=33,ShortcutsEnabled=true,Enabled=!saved,AccessibleName="32 位设备授权码"};
            edit.SetBounds(12,9,430,24);
            var input=new Night.Surface{BackColor=Night.Field};
            input.Controls.Add(edit);input.Click+=(s,e)=>edit.Focus();
            bool maySave=action=="checkBand" || link;
            var remember=new Night.Choice(true){Text=link?"验证并请求启动后，加密保存授权和回连地址":"验证成功后在本机加密保存授权和回连地址",Enabled=!saved};
            var agree=new Night.Choice{Text="这是我的手环 9 NFC，允许蓝牙直连及系统配对"};
            var join=new Night.Choice(true){Text=update?"手环确认 V1.0.2 后，启动桌宠并联动表情":"验证后启动已有桌宠，不会自动安装或升级",Visible=canJoin,Checked=canJoin};
            var ok=new Night.Capsule(true){Text=install?"安装桌宠":launch?"打开桌宠":"验证连接",DialogResult=DialogResult.OK,Enabled=false};
            if(link)ok.Text="验证并联动";if(update)ok.Text="更新桌宠";
            var cancel=new Night.Capsule{Text="取消",DialogResult=DialogResult.Cancel};
            if(canJoin){
                EventHandler syncJoin=(s,e)=>{
                    if(update){
                        ok.Text=join.Checked?"升级并联动":"仅升级";
                        agree.Checked=false;
                        return;
                    }
                    hint.Text=join.Checked?(observeOnly?"验证并启动桌宠。隐藏后等手环返回，最多 90 秒。":"验证并启动桌宠。意外隐藏 15 秒后可尝试重开。"):"验证手环连接并读取桌宠安装状态。";
                    ok.Text=join.Checked?"连接并联动":"仅验证手环";
                    agree.Checked=false;
                };
                join.CheckedChanged+=syncJoin;
                syncJoin(null,EventArgs.Empty);
            }
            card.Controls.AddRange(new Control[]{hint,desc,reuse,input,remember,join});
            d.Controls.AddRange(new Control[]{title,id,card,agree,cancel,ok});
            d.CancelButton=cancel;
            Night.FinishLayout(d);
            Action layout=()=>{
                bool manual=!reuse.Checked;
                desc.Text=manual?"请输入这只手环的 32 位十六进制设备授权码。\n请勿输入小米账号密码或短信验证码。":update?"V1.0.2 摇晃可触发微笑，可调节动作灵敏度。若手环停在应用列表，请打开「星眸桌宠」。":"如果 Windows 未列出这只手环，星眸将尝试一次已保存的回连地址。";
                input.Visible=manual;remember.Visible=manual && maySave;
                Func<Control,int,int,int> lines=(field,width,min)=>Math.Max(min,4+(int)Math.Ceiling(
                    Night.Length(field.Text,field.Font,Night.Px(width))*100.0/Night.Px(100)));
                int heading=lines(hint,444,26);
                int body=lines(desc,442,38);
                Night.Place(hint,16,15,460,heading);
                Night.Place(desc,16,19+heading,458,body);
                int y=26+heading+body;
                if(saved){
                    int reuseHeight=lines(reuse,390,36);
                    Night.Place(reuse,16,y,458,reuseHeight);
                    y+=reuseHeight+5;
                }
                if(manual){
                    Night.Place(input,16,y,458,37);y+=44;
                    if(maySave){int h=lines(remember,390,36);Night.Place(remember,16,y,458,h);y+=h+5;}
                }
                if(canJoin){int h=lines(join,390,36);Night.Place(join,16,y,458,h);y+=h+5;}
                Night.Place(card,24,86,492,y+10);
                int consentHeight=lines(agree,443,37);
                Night.Place(agree,24,y+107,492,consentHeight);
                y+=consentHeight-37;
                Night.Place(cancel,242,y+159,118,40);Night.Place(ok,372,y+159,144,40);
                var size=new Size(Night.Px(540),Night.Px(y+221));
                if(!d.Visible)d.ClientSize=size;
                else{
                    var area=Screen.FromControl(d).WorkingArea;
                    int available=Math.Max(Night.Px(160),area.Bottom-d.Top-(d.Height-d.ClientSize.Height)-14);
                    d.AutoScrollMinSize=Size.Empty;
                    d.ClientSize=new Size(Math.Min(size.Width,area.Width-40),Math.Min(size.Height,available));
                    d.AutoScroll=d.ClientSize!=size;
                    if(d.AutoScroll)d.AutoScrollMinSize=size;
                }
            };
            EventHandler validate=(s,e)=>{
                edit.Enabled=remember.Enabled=!reuse.Checked;
                if(reuse.Checked){remember.Checked=false;if(edit.Text.Length>0){edit.Clear();edit.ClearUndo();}}
                ok.Enabled=agree.Checked && ((saved && reuse.Checked) || Regex.IsMatch(edit.Text,@"\A[0-9a-fA-F]{32}\z"));
            };
            reuse.CheckedChanged+=(s,e)=>{agree.Checked=false;layout();validate(s,e);};
            remember.CheckedChanged+=(s,e)=>agree.Checked=false;
            edit.TextChanged+=(s,e)=>{agree.Checked=false;validate(s,e);};
            agree.CheckedChanged+=validate;
            layout();validate(null,EventArgs.Empty);
            bool approved=d.ShowDialog(this)==DialogResult.OK && agree.Checked && ok.Enabled;
            existing=approved && saved && reuse.Checked;
            startAfter=approved && canJoin && join.Checked;
            persist=approved && !existing && (action=="checkBand" || link) && remember.Checked;
            var value=approved?edit.Text:null;
            edit.Clear();return value;
        }
    }
    static void Startup(bool enabled){
        const string name="OrbitDeskDot",legacy="OrbitDeskMimi";
        string cmd="\""+Application.ExecutablePath+"\" --login";
        using(var key=Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run")){
            string existing=key.GetValue(name) as string;
            if(existing!=null && !String.Equals(existing,cmd,StringComparison.OrdinalIgnoreCase)){
                // Portable and installed copies share the preference. Saving
                // e.g. a wake word must not move the installed login entry.
                var data=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                var installed=Path.Combine(data,"Programs","OrbitDesk");
                var exe=Path.Combine(installed,"OrbitDesk.exe");
                if(!Path.IsPathRooted(data) || !String.Equals(existing,"\""+exe+"\" --login",StringComparison.OrdinalIgnoreCase) ||
                   !File.Exists(exe) || !File.Exists(Path.Combine(installed,"OrbitDesk.package")))throw new IOException();
                if(enabled)return;
            }
            if(enabled)key.SetValue(name,cmd,RegistryValueKind.String);
            else if(existing!=null)key.DeleteValue(name,false);
            if(String.Equals(key.GetValue(legacy) as string,cmd,StringComparison.OrdinalIgnoreCase))
                key.DeleteValue(legacy,false);
        }
    }
    Process localTest;
    void StopTest(){
        if(localTest!=null)try{localTest.StandardInput.Close();}catch{}
    }
    async Task<Map> CheckLocal(string word,string near,bool strict,bool sensitive,bool button=false){
        const string phrase=@"\A[A-Za-z\u4e00-\u9fff]+(?: [A-Za-z\u4e00-\u9fff]+)*\z";
        if(!button && (String.IsNullOrEmpty(word) || word.Length>40 || !Regex.IsMatch(word,phrase)))return Error("INVALID_SETTINGS");
        if(near!=null && (word==near || near.Length>40 || !Regex.IsMatch(near,phrase)))return Error("INVALID_NEAR_WORD");
        var cmd=new ProcessStartInfo(Worker,button?"--key-test":"--word-test"){
            WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,
            StandardOutputEncoding=Utf8,StandardErrorEncoding=Utf8,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true
        };
        using(var child=Process.Start(cmd)){
            localTest=child;
            try{
                child.ErrorDataReceived+=(s,e)=>{};child.BeginErrorReadLine();
                var request=new Map{{"confirmed",true}};
                if(!button)request["keyword"]=word;
                if(near!=null)request["nearWord"]=near;
                if(strict)request["strictWake"]=true;
                if(sensitive)request["sensitiveWake"]=true;
                byte[] buf=Utf8.GetBytes(Json().Serialize(request)+"\n");
                child.StandardInput.BaseStream.Write(buf,0,buf.Length);
                child.StandardInput.BaseStream.Flush();
                var timer=Task.Delay(button?40000:28000);
                for(int i=0;i<2;i++){
                    Task<string> line=child.StandardOutput.ReadLineAsync();
                    if(await Task.WhenAny(timer,line)!=line)return Error("TIMEOUT");
                    string item=await line;
                    if(item==null || item.Length>512)return Error("BAD_REPLY");
                    if(i==0 && item=="{\"ready\":true}"){
                        if(IsDisposed || browser.CoreWebView2==null || browser.CoreWebView2.Source!=Home)return Error("CANCELLED");
                        browser.CoreWebView2.PostWebMessageAsJson(button?"{\"event\":\"keyReady\"}":"{\"event\":\"wordReady\"}");
                        continue;
                    }
                    return Json().Deserialize<Map>(item);
                }
                return Error("BAD_REPLY");
            }finally{
                StopTest();
                localTest=null;
                // Each successful/failed result is written only after the listener has closed.
                // On timeout the process also loses its input lease.
                try{if(!child.WaitForExit(120))child.Kill();}catch{}
            }
        }
    }
    CancellationTokenSource nearby;
    void CancelNearby(){
        if(nearby!=null)nearby.Cancel();
    }
    protected override void OnDeactivate(EventArgs e){
        CancelNearby();base.OnDeactivate(e);
    }
    async Task<Map> NearbyRequest(Map args){
        if(!ActivePairWindow() || busy || nearby!=null)return Error("CANCELLED");
        string who=TextOf(args,"target");
        string suffix=who=="dock"?TextOf(args,"suffix"):null;
        if(!((who=="band" && args.Count==1) ||
             (who=="dock" && args.Count==2 && NearbyNames.Suffix(suffix))))return Error("INVALID_ARGUMENTS");
        using(var scope=new CancellationTokenSource(14000)){
            nearby=scope;
            try{
                var snapshot=await Task.Run(()=>ToWorker("status",new Map()));
                if(scope.IsCancellationRequested || !ActivePairWindow() || busy || !NearbyProbe.CanScan(snapshot,suffix))
                    return Error("CANCELLED");
                var state=await Task.Run(()=>NearbyProbe.Run(suffix,scope.Token));
                if(scope.IsCancellationRequested || !ActivePairWindow())return Error("CANCELLED");
                return new Map{{"ok",true},{"result",state}};
            }finally{nearby=null;}
        }
    }
    protected override void OnFormClosing(FormClosingEventArgs e){
        CancelNearby();
        if(DesktopUpdateBusy && !desktopClosing && e.CloseReason==CloseReason.UserClosing){
            e.Cancel=true;
            if(!desktopCommit)desktopCancel.Cancel();
            return;
        }
        if(uploading && e.CloseReason==CloseReason.UserClosing){
            e.Cancel=true;
            WindowState=FormWindowState.Minimized;
            return;
        }
        speakerExpiry.Stop();speakerFlow.Clear();
        StopTest();base.OnFormClosing(e);
    }
    static Map ShowControl(){
        // This operation has no arguments. The user calls from the native panel.
        var view=ToWorker("status",new Map());
        if(!Ok(view))return view;
        var voice=(Map)view["voice"];
        var audio=(Map)view["dock"];
        if(!true.Equals(voice["bound"]))return Error("NOT_BOUND");
        if(!true.Equals(audio["online"]))return Error("DOCK_OFFLINE");
        if(!true.Equals(audio["safe"]))return Error("NO_METER");
        if(true.Equals(voice["running"])){
            return PanelSignal.Show()?new Map{{"ok",true},{"opened",true}}:Error("PANEL_BUSY");
        }
        var cmd=new ProcessStartInfo(Worker,"--panel"){
            WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden
        };
        using(var child=Process.Start(cmd)){
            for(int i=0;i<55;i++){
                if(child.WaitForExit(100))return Error("PANEL_BUSY");
                if(PanelSignal.Show())return new Map{{"ok",true},{"opened",true}};
            }
            return Error("PANEL_BUSY");
        }
    }
    static Map LaunchInBrowser(string url){
        try{
            using(var opened=Process.Start(new ProcessStartInfo(url){UseShellExecute=true})){
                return new Map{{"ok",true},{"opened",true}};
            }
        }catch(System.ComponentModel.Win32Exception){return Error("NO_BROWSER");}
        catch(InvalidOperationException){return Error("NO_BROWSER");}
    }
    async Task<Map> HandleRequest(string action,Map args,int requestId) {
        if(!Array.Exists(Allowed,a=>a==action))return Error("UNKNOWN_ACTION");
        if(action=="installDesktop" || action=="cancelDesktop")return await UpdateDesktop(action,args,requestId);
        if(action=="desktopRendered"){
            if(probe || !gotStatus || desktopReady==null || args.Count!=0)return Error("CANCELLED");
            ConfirmDesktopStarted();
            return new Map{{"ok",true},{"accepted",desktopApplied}};
        }
        if(desktopCommit || desktopClosing)return Error("BUSY");
        if(action=="saveRelease" || action=="autoRelease" || action=="checkRelease" || action=="showReleases"){
            if(probe || (action!="autoRelease" && !ActivePairWindow()))return Error("CANCELLED");
            if(checkingRelease || busy || uploading)return Error("BUSY");
            if(action!="saveRelease" && args.Count!=0)return Error("INVALID_ARGUMENTS");
            checkingRelease=true;
            try{
                if(action=="showReleases")return LaunchInBrowser("https://github.com/DocWorkBox/OrbitDesk/releases");
                return await Task.Run(()=>ToWorker(action,args));
            }finally{checkingRelease=false;}
        }
        if(action=="docTeaching" || action=="docHomepage"){
            if(args.Count!=0 || !ActivePairWindow())return Error("CANCELLED");
            string url=action=="docTeaching"?"https://space.bilibili.com/12710942/":"https://docworkbox.com/";
            return LaunchInBrowser(url);
        }
        if((action=="listPhones" || action=="linkPhone" || action=="savePhoneKit") && !PhoneKit.Included)
            return Error("UNKNOWN_ACTION");
        if(action=="cancelNearby"){
            if(args.Count!=0)return Error("INVALID_ARGUMENTS");
            CancelNearby();return new Map{{"ok",true}};
        }
        if(action=="nearby")return await NearbyRequest(args);
        if(action!="status" && action!="catalog" && action!="frames")CancelNearby();
        if(action=="ownerBand" && (args.Count<1 || args.Count>2 || !args.ContainsKey("device_id") ||
           !(args["device_id"] is string) || (args.Count==2 && !args.ContainsKey("observe_only") &&
           (!args.ContainsKey("review") || !true.Equals(args["review"])))))return Error("INVALID_ARGUMENTS");
        if(action=="importBand" && (args.Count<1 || args.Count>2 || !args.ContainsKey("device_id") ||
           !(args["device_id"] is string) || (args.Count==2 && !args.ContainsKey("observe_only"))))return Error("INVALID_ARGUMENTS");
        args.Remove("auth_key");args.Remove("confirmed");args.Remove("source");
        if(action=="cancelWord" || action=="cancelKey"){StopTest();return new Map{{"ok",true}};}
        bool exclusive=Array.IndexOf(new[]{"scan","status","catalog","prompt","frames","verifyPackage"},action)<0;
        if(exclusive && busy)return Error("BUSY");
        if(exclusive)busy=true;
        Mutex operation=null;
        try {
            if(Array.IndexOf(new[]{"scan","linkBand","linkPhone","importBand","ownerBand","pairLocalBand","checkBand",
                    "installBand","openBand","updateBand","forgetBand","bandAuto"},action)>=0){
                bool first;
                operation=new Mutex(false,RadioJob,out first);
                if(!first)return Error("BUSY");
            }
            if(action=="dockHistory" && (!ActivePairWindow() || probe || args.Count!=1 || !Regex.IsMatch(TextOf(args,"suffix")??"",@"\A[0-9A-F]{4}\z")))return Error("CANCELLED");
            if(action=="bandHistory" && (!ActivePairWindow() || args.Count!=1 || !Regex.IsMatch(TextOf(args,"device_id")??"",@"\A[0-9a-f]{16}\z")))return Error("CANCELLED");
            if(action=="inspectDot" && (!ActivePairWindow() || args.Count!=0 || probe))return Error("CANCELLED");
            if(action=="listNewSpeakers" || action=="pairNewSpeaker"){
                if(!ActivePairWindow())return Error("CANCELLED");
                if((action=="listNewSpeakers" && args.Count!=0) ||
                   (action=="pairNewSpeaker" && (args.Count!=1 || !Regex.IsMatch(
                     TextOf(args,"ticket"),@"\A[a-f0-9]{32}\z"))))return Error("INVALID_ARGUMENTS");
                var current=await Task.Run(()=>ToWorker("status",new Map()));
                if(!Ok(current))return current;
                var voice=current["voice"] as Map;
                if(voice==null || !false.Equals(voice["running"])){speakerFlow.Clear();return Error("STOP_FIRST");}
                if(!ActivePairWindow())return Error("CANCELLED");
                if(action=="listNewSpeakers"){
                    speakerExpiry.Stop();
                    var found=await speakerFlow.Discover();
                    if(Ok(found) && !IsDisposed)speakerExpiry.Start();
                    return found;
                }
                speakerExpiry.Stop();
                return await speakerFlow.Pair(TextOf(args,"ticket"),suffix=>
                    ConfirmDecision("pairNewSpeaker",suffix));
            }
            if(action=="settingsBluetooth" || action=="settingsSound" || action=="settingsMicrophone"){
                if(probe || args.Count!=0 || !Visible || (!ContainsFocus && ActiveForm!=this))return Error("CANCELLED");
                string uri=action=="settingsBluetooth"?"ms-settings:bluetooth":
                    action=="settingsSound"?"ms-settings:sound":"ms-settings:privacy-microphone";
                using(var settings=Process.Start(new ProcessStartInfo(uri){UseShellExecute=true})){
                    return new Map{{"ok",true},{"opened",true}};
                }
            }
            if(action=="codexPluginAdd" || action=="codexPluginRemove"){
                if(args.Count!=0 || probe)return Error("CANCELLED");
                if(!ConfirmDecision(action))return Error("CANCELLED");
                args["confirmed"]=true;
            }
            if(action=="saveBandKit"){
                if(args.Count!=0 || probe || !BandKit.Included)return Error("BAND_PACKAGE");
                using(var dlg=new SaveFileDialog{Title="保存手环快应用 V1.0.2 · 请选择新的本地文件",
                    Filter="星眸桌宠安装包|*.rpk",FileName=BandKit.Name,DefaultExt="rpk",OverwritePrompt=false,RestoreDirectory=true}){
                    if(dlg.ShowDialog(this)!=DialogResult.OK)return Error("CANCELLED");
                    string path=dlg.FileName;
                    if(!await Task.Run(()=>BandKit.Export(path)))return Error("BAND_PACKAGE");
                    return new Map{{"ok",true},{"saved",true}};
                }
            }
            if(action=="savePhoneKit"){
                if(args.Count!=0 || probe || !PhoneKit.Included)return Error("PHONE_PACKAGE");
                using(var dlg=new SaveFileDialog{Title="保存星眸互联安装包 · 请选择新的本地文件",
                    Filter="Android 安装包|*.apk",FileName=PhoneKit.Name,DefaultExt="apk",OverwritePrompt=false,RestoreDirectory=true}){
                    if(dlg.ShowDialog(this)!=DialogResult.OK)return Error("CANCELLED");
                    string path=dlg.FileName;
                    if(!await Task.Run(()=>PhoneKit.Export(path)))return Error("PHONE_PACKAGE");
                    return new Map{{"ok",true},{"saved",true}};
                }
            }
            if(action=="showControl"){
                if(args.Count!=0 || probe)return Error("INVALID_ARGUMENTS");
                return await Task.Run(()=>ShowControl());
            }
            if(action=="testKey"){
                if(probe || !ActivePairWindow() || args.Count!=0 || !gotStatus)return Error("CANCELLED");
                return await CheckLocal(null,null,false,false,true);
            }
            if(action=="testWord"){
                bool withNear=args.ContainsKey("nearWord");
                bool withStrict=args.ContainsKey("strictWake");
                bool withSensitive=args.ContainsKey("sensitiveWake");
                if(args.Count!=(withNear?2:1)+(withStrict?1:0)+(withSensitive?1:0) || !args.ContainsKey("keyword") ||
                    (withStrict && !(args["strictWake"] is bool)) || (withSensitive && !(args["sensitiveWake"] is bool)) ||
                    (withSensitive && withStrict))return Error("INVALID_SETTINGS");
                return await CheckLocal(TextOf(args,"keyword"),withNear?TextOf(args,"nearWord"):null,
                    withStrict && (bool)args["strictWake"],withSensitive && (bool)args["sensitiveWake"]);
            }
            bool observeOnly=args.ContainsKey("observe_only");
            if(observeOnly && ((action!="linkPhone" && action!="linkBand" && action!="importBand" && action!="ownerBand" && action!="checkBand" && action!="updateBand") || !true.Equals(args["observe_only"])))
                return Error("INVALID_ARGUMENTS");
            var device=TextOf(args,"device_id");
            if(action=="bandAuto"){
                if(probe || PhoneKit.Included || !ActivePairWindow() || !gotStatus || args.Count!=2 ||
                   !args.ContainsKey("enabled") || !(args["enabled"] is bool) || device=="" ||
                   Vault.SingleReady()!=device)return Error("SELECT_DEVICE");
                bool enabled=(bool)args["enabled"];
                var row=DirectRecord();
                Vault.Preference(device,!enabled?"off":Flag(row,"observe_only")?"wait":"follow");
                if(enabled)StartBandWatch();
                return new Map{{"ok",true},{"enabled",enabled}};
            }
            if(action=="ownerBand"){
                if(!ActivePairWindow() || PhoneKit.Included || !gotStatus ||
                    (device!="" && !importable.Contains(device) && !occupied.Contains(device)))return Error("CANCELLED");
                if(device!="" && Vault.Has(device))return Error("ENROLL_PROTECTED");
                // Only the explicit review action releases the account result without
                // offering verification. A busy import waits for manual release.
                bool view=args.ContainsKey("review");
                if(view && !occupied.Contains(device))return Error("CANCELLED");
                using(var dialog=new OwnerWindow(Worker,device,view,observeOnly,occupied.Contains(device))){
                    string original=Text;
                    dialog.Progress=stage=>{if(!IsDisposed)Text=original+" · "+stage;};
                    try{
                        Text=original+" · 本机确认";
                        if(dialog.ShowDialog(this)!=DialogResult.OK || dialog.Result==null)
                            return Error(dialog.Problem==null?"CANCELLED":"OWNER_"+dialog.Problem);
                        return dialog.Result;
                    }finally{dialog.Progress=null;if(!IsDisposed)Text=original;}
                }
            }
            bool remember=false,existing=false;
            string auth=null;
            bool importing=action=="importBand";
            if(importing){
                if(!ActivePairWindow() || PhoneKit.Included || !gotStatus ||
                   (device!="" && !importable.Contains(device)))return Error("CANCELLED");
                string picked=device;
                using(var dlg=new ConfirmBandShare(picked,observeOnly)){
                    if(dlg.ShowDialog(this)!=DialogResult.OK || !ActivePairWindow())return Error("CANCELLED");
                    device=dlg.Target;
                    if(device==null || !Regex.IsMatch(device,@"\A[a-f0-9]{16}\z") ||
                       (picked!="" && (picked!=device || !importable.Contains(device))))return Error("DEVICE_CHANGED");
                    if(Vault.Has(device))return Error("ENROLL_PROTECTED");
                    auth=dlg.Consume();
                    if(String.IsNullOrEmpty(auth))return Error("CANCELLED");
                    remember=dlg.Remember;
                    action=dlg.Launch?"connectBand":"checkBand";
                    args["device_id"]=device;
                    if(!dlg.Launch)args.Remove("observe_only");
                    args["auth_key"]=auth;
                    args["confirmed"]=true;
                }
            }
            if(action=="pairLocalBand"){
                long tick;
                if(probe || PhoneKit.Included || !ActivePairWindow() || args.Count!=1 ||
                   !Regex.IsMatch(device,@"\A[0-9a-f]{16}\z"))return Error("CANCELLED");
                if(!enrollment.TryGetValue(device,out tick))return Error("NO_FRESH_SCAN");
                enrollment.Remove(device);
                if(existingUsers.Contains(device) || Vault.Has(device))return Error("ENROLL_PROTECTED");
                if(sessionTime.ElapsedMilliseconds-tick>90000)return Error("NO_FRESH_SCAN");
                if(!AuthorizeFirstUse(device) || !ActivePairWindow())return Error("CANCELLED");
                if(sessionTime.ElapsedMilliseconds-tick>90000)return Error("NO_FRESH_SCAN");
                if(existingUsers.Contains(device) || Vault.Has(device))return Error("ENROLL_PROTECTED");
                args["confirmed"]=true;
                args["new_nfc"]=true;
                args["save_here"]=true;
            }
            if(action=="linkPhone"){
                if(args.Count!=(observeOnly?2:1) || !Regex.IsMatch(TextOf(args,"phone_id"),@"\A[0-9a-f]{16}\z"))return Error("PHONE_UNKNOWN");
                if(!ConfirmDecision(action,"",observeOnly))return Error("CANCELLED");
                args["confirmed"]=true;
            }
            if(action=="selectDock"){
                string suffix=TextOf(args,"suffix");
                if(args.Count!=1 || !Regex.IsMatch(suffix,@"\A[0-9A-F]{4}\z"))return Error("CHOOSE_DOCK");
                if(!ConfirmDecision(action,suffix))return Error("CANCELLED");
                args["confirmed"]=true;
            }
            if(action=="unbindDot"){
                if(!ConfirmDecision(action))return Error("CANCELLED");
                args["confirmed"]=true;
            }
            if(action=="forgetBand"){
                if(!Regex.IsMatch(device,@"\A[0-9a-f]{16}\z"))return Error("SELECT_DEVICE");
                if(!ConfirmDecision(action,device.Substring(10).ToUpperInvariant()))return Error("CANCELLED");
                try{Vault.Forget(device);}catch{return Error("AUTH_STORE_FAILED");}
                return new Map{{"ok",true},{"forgotten",true}};
            }
            if(action=="syncPack"){
                string pack=TextOf(args,"id");
                if(args.Count!=2 || !Regex.IsMatch(pack,@"\A[a-z][a-z0-9-]{2,39}\z") ||
                   !Regex.IsMatch(TextOf(args,"sha256"),@"\A[a-f0-9]{64}\z"))return Error("INVALID_PACK");
                if(!ConfirmDecision(action,pack))return Error("CANCELLED");
                args["confirmed"]=true;
            }
            if(!importing && (action=="checkBand" || action=="installBand" || action=="openBand" || action=="linkBand" || action=="updateBand")){
                bool pauseCurrent=action=="updateBand" && args.ContainsKey("pause_current") && true.Equals(args["pause_current"]);
                if(args.Count!=(observeOnly?2:1)+(pauseCurrent?1:0) || !Regex.IsMatch(device,@"\A[0-9a-f]{16}\z"))return Error("SELECT_DEVICE");
                bool saved=false;
                try{saved=Vault.Has(device);if(Vault.Pending(device) && action!="checkBand")return Error("BIND_UNCERTAIN");}
                catch{return Error("SAVED_AUTH_UNAVAILABLE");}
                if(action=="linkBand" && saved){
                    if(probe || !gotStatus || !ActivePairWindow())return Error("CANCELLED");
                    return await Task.Run(()=>ResumeSaved(device,observeOnly,false));
                }
                bool startAfter;
                if(pauseCurrent){
                    if(!saved)return Error("UPDATE_TARGET_CHANGED");
                    auth=DeviceConsent("updateLiveBand",device,saved,observeOnly,out existing,out remember,out startAfter);
                    if(!startAfter || !existing)return Error("CANCELLED");
                }else auth=DeviceConsent(action,device,saved,observeOnly,out existing,out remember,out startAfter);
                if(auth==null)return Error("CANCELLED");
                if(startAfter && action=="updateBand")args["link_after"]=true;
                else if(startAfter)action="connectBand";
                else if(action=="checkBand" || action=="updateBand")args.Remove("observe_only");
                if(!existing && Vault.Pending(device))return Error("BIND_UNCERTAIN");
                if(existing){try{auth=Vault.Read(device);}catch{return Error("SAVED_AUTH_UNAVAILABLE");}}
                args["auth_key"]=auth;args["confirmed"]=true;
            }
            if(action=="importPack"){
                using(var dlg=new OpenFileDialog{Filter="星眸表情包|*.orbitface;*.zip",CheckFileExists=true,Multiselect=false,RestoreDirectory=true}){
                    if(dlg.ShowDialog(this)!=DialogResult.OK)return Error("CANCELLED");
                    args["source"]=dlg.FileName;
                }
            }
            if(!await queue.WaitAsync(1200))return Error("BUSY");
            Map result;
            uploading=IsUpload(action);
            try{
                Action<int,int> progress=null;
                if(uploading){
                    progress=(sent,total)=>BeginInvoke((Action)(()=>{
                        if(IsDisposed || !uploading || browser.CoreWebView2==null || browser.CoreWebView2.Source!=Home)return;
                        try{
                            browser.CoreWebView2.PostWebMessageAsJson(Json().Serialize(
                               new {@event="upload",id=requestId,sent=sent,total=total}));
                        }catch(InvalidOperationException){}
                    }));
                }
                result=await Task.Run(()=>ToWorker(action,args,progress));
            }
            finally{uploading=false;queue.Release();}
            if(action=="pairLocalBand" && !Ok(result) && Vault.Pending(device))return Error("BIND_UNCERTAIN");
            if(!Ok(result))return result;
            if((action=="pairLocalBand" || (action=="checkBand" && existing)) &&
               result.ContainsKey("authenticated") && true.Equals(result["authenticated"])){
                try{
                    if(action=="pairLocalBand" && (!result.ContainsKey("enrolled") || !true.Equals(result["enrolled"])))
                        return Error("BIND_UNCERTAIN");
                    if(Vault.Pending(device))Vault.Complete(device,true);
                    else if(action=="pairLocalBand")return Error("BIND_UNCERTAIN");
                }catch{return Error("BIND_UNCERTAIN");}
            }
            // A direct link has its own private launcher response. Status, scan
            // and asynchronous app receipts never enter this save path.
            result.Remove("saved_target");
            bool checkedDevice=action=="checkBand" && remember;
            bool started=action=="linkBand" && remember && BandVault.DirectStart(result);
            bool combined=action=="connectBand" && remember && (BandVault.DirectStart(result) ||
                (result.ContainsKey("installed") && false.Equals(result["installed"]) && !result.ContainsKey("link") &&
                 result.ContainsKey("installed_version") && result["installed_version"]==null));
            if((checkedDevice || started || combined) && result.ContainsKey("authenticated") && true.Equals(result["authenticated"])){
                try{
                    bool written=Vault.SaveAfterCheck(device,BandVault.WithLocation(device,auth),remember,true,!importing);
                    // Same local identifier as the next status list. Never
                    // return a Bluetooth address, share link or device grant.
                    if(importing && written)result["saved_target"]=device;
                }catch{result["save_error"]=true;}
            }
            auth=null;
            if(action=="status" || action=="scan"){
                result["phoneKit"]=PhoneKit.Included;
                result["desktopOnly"]=!PhoneKit.Included;
                result["bandKit"]=BandKit.Included;
                var band=result["band"] as Map;
                try{
                    var rows=Vault.Devices((System.Collections.IEnumerable)band["devices"]);
                    RememberScan(action=="scan",band,rows);
                    band["devices"]=rows;
                    if(!probe)band["resume"]=BandPreference((Map)band["link"]);
                }catch{importable.Clear();occupied.Clear();enrollment.Clear();band["error"]="SAVED_AUTH_UNAVAILABLE";}
            }
            if(action=="settings"){try{Startup(true.Equals(args["autostart"]));}catch{return Error("STARTUP_FAILED");}}
            if(action=="exportDiagnostics"){
                using(var dlg=new SaveFileDialog{Filter="本机诊断 JSON|*.json",FileName="OrbitDesk-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".json",RestoreDirectory=true}){
                    if(dlg.ShowDialog(this)!=DialogResult.OK)return Error("CANCELLED");
                    File.WriteAllText(dlg.FileName,Json().Serialize(result["report"]),Utf8);
                    result.Remove("report");
                }
            }
            return result;
        } finally {if(operation!=null)operation.Dispose();args.Remove("auth_key");if(exclusive)busy=false;}
    }
    void Receive(object sender,CoreWebView2WebMessageReceivedEventArgs e) {
        if(IsDisposed || Disposing || !IsHandleCreated || e.Source!=Home ||
            browser.CoreWebView2==null || browser.CoreWebView2.Source!=Home)return;
        try {
            string raw=e.WebMessageAsJson;
            if(raw==null || raw.Length>4000)return;
            // WebView2 callbacks on this STA cannot nest. Leave WebMessageReceived
            // before any handler can open a modal, especially the private account
            // WebView. Copy only the bounded message and recheck its host on return.
            BeginInvoke((Action)(()=>DispatchMessage(raw)));
        }catch(InvalidOperationException){/* the window was closed */}
    }
    async void DispatchMessage(string raw){
        if(IsDisposed || Disposing || !IsHandleCreated || browser.IsDisposed ||
            browser.CoreWebView2==null || browser.CoreWebView2.Source!=Home)return;
        int id=-1; Map output;
        try {
            var d=Json().Deserialize<Map>(raw);
            if(!d.ContainsKey("id") || !(d["id"] is int))return;
            id=(int)d["id"];
            var args=d.ContainsKey("args")?d["args"] as Map:null;
            string action=TextOf(d,"action");
            if(probe && exampleBand && action=="bandHistory"){
                output=new Map{{"ok",true},{"result","recent"},{"failures",7},{"age_s",12},{"limited",false}};
            }else if(probe && action=="codexPlugin"){
                // Render-only fixture. No catalog generation, CLI or Windows Settings.
                output=new Map{{"ok",true},{"direct",true},{"manual","codex plugin marketplace add 'C:\\Sample\\Catalog'"}};
            }else{
                if(probe && !Array.Exists(new[]{"status","catalog","frames","prompt","verifyPackage"},a=>a==action))return;
                output=await HandleRequest(action,args??new Map(),id);
            }
            if(probe && exampleDesktop && action=="catalog" && Ok(output))output["selected"]=ExamplePack();
            if(action=="status" && Ok(output)){
                gotStatus=true;
                if(desktopApplied)output["desktopUpdated"]=true;
                else if(desktopReady!=null)output["desktopStarting"]=true;
                // The render harness must not inherit a real Bluetooth target.
                // A sticky physical selection would hide the simulated history.
                if(probe)output["band"]=new Map{{"authenticated",false},{"installed",false},{"devices",new Map[0]}};
                if(probe && exampleDesktop){
                    // Synthetic preview only. No device or user identifiers from this profile.
                    string sample=Environment.GetEnvironmentVariable("ORBIT_TEST_RELEASE");
                    if(sample=="new" || sample=="offline" || sample=="current" || sample=="missing"){
                        bool newer=sample=="new";
                        output["updates"]=new Map{{"repo","DocWorkBox/OrbitDesk"},{"auto",true},{"due",false},
                            {"pc",newer?"1.1.0":"1.0.2"},{"pet",newer?2:1},{"checked",1797912000},
                            {"pcNew",newer},{"petNew",newer},{"problem",sample=="offline"?"network":sample=="missing"?"not_found":""}};
                    }
                    bool call=Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE")=="speaking";
                    output["settings"]=new Map{{"keyword","你好星眸"},{"key","toggle"},{"autostart",true},{"workEvents",true},{"reconnect",true},{"sensitiveWake",!call}};
                    output["dock"]=new Map{{"online",true},{"safe",true},{"suffix","8352"},{"battery",100},{"mic","ready"},{"speaker","ready"}};
                    output["voice"]=new Map{{"running",true},{"fresh",true},{"web",true},{"bound",true},{"hits",3},
                        {"state",call?"SPEAKING":"LOCAL_KEYWORD"},{"key_status","READY"},{"key_action","call"}};
                    var exampleVoice=(Map)output["voice"];
                    exampleVoice["key_test_supported"]=true;exampleVoice["key_hits"]=0;
                    exampleVoice["local_checks"]=true;exampleVoice["input_available"]=!call;
                    exampleVoice["dual_ready"]=!call;
                    string busy=Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE");
                    if(busy=="mic-busy" || busy=="speaker-busy"){
                        exampleVoice["state"]=busy=="mic-busy"?"MIC_BUSY":"AUDIO_BUSY";
                        exampleVoice["key_status"]="OFF";exampleVoice["dual_ready"]=false;exampleVoice["input_available"]=false;
                    }
                    if(busy=="offline"){
                        output["dock"]=new Map{{"online",false},{"safe",false},{"suffix","8352"},{"mic","missing"},{"speaker","missing"}};
                        exampleVoice["state"]="DOCK_OFFLINE";exampleVoice["key_status"]="OFF";exampleVoice["dual_ready"]=false;
                    }
                    exampleVoice["last_trigger"]="KEYWORD";exampleVoice["duplex"]=3;exampleVoice["output_signal"]=3;
                    exampleVoice["call_ui_and_audio"]=true;
                    var attempt=new Map{{"dial",17},{"capture",614},{"ui",990},{"duplex",805},{"signal",1331}};
                    if(!call){attempt["finish"]=32150;attempt["result"]="ENDED";}
                    exampleVoice["attempt"]=attempt;
                    var deskBand=output["band"] as Map;
                    deskBand["devices"]=new Map[]{new Map{{"device_id","1234567812345678"},{"name","小米手环 9 NFC"},
                            {"paired",false},{"connected",true},{"remembered",true},{"saved",true}}};
                    deskBand["resume"]=new Map{{"eligible",true},{"enabled",true},{"service",true},{"paused",false},{"connecting",false}};
                    bool legacy=Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE")=="legacy";
                    bool prior=Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE")=="prior";
                    if(prior){
                        ((Map[])deskBand["devices"])[0]["live_update"]=true;
                        ((Map)output["settings"])["key"]="call";
                    }
                    output["selected_pack"]=ExamplePack();
                    deskBand["link"]=new Map{{"running",true},{"fresh",true},{"route","direct"},{"version",legacy?8:prior?16:19},
                         {"state","ACK"},{"last_event","state"},{"ack",206},{"frames",3012},{"light","held"},
                         {"advancing",true},{"frame_run_sec",954},{"active_pack",legacy?null:ExamplePack()},{"reported_face",call?"working":"idle"},
                         {"observed_sec",954},{"power_age",25},{"power",new Map{{"percent",100},{"charge","charging"}}}};
                    if(!legacy && !prior){
                        var demo=deskBand["link"] as Map;
                        var mode=Environment.GetEnvironmentVariable("ORBIT_TEST_MOTION");
                        bool enabled=mode=="shake" || mode=="sensitive" || mode=="unavailable";
                        demo["sense_requested"]=enabled;demo["motion_level"]=mode=="sensitive"?2:1;
                        demo["sense"]=mode=="unavailable"?"unavailable":enabled?"listening":"off";
                        if(mode=="shake"){demo["gesture"]="shake";demo["gesture_face"]="done";demo["reported_face"]="done";}
                        demo["command_stage"]=mode=="off"?"sent_to_band":"device_confirmed";
                        demo["command_face"]=call?"working":"idle";
                        string sim=Environment.GetEnvironmentVariable("ORBIT_TEST_RESUME");
                        if(sim=="dial" || sim=="retry" || sim=="receipt" || sim=="pause"){
                            bool retry=sim=="retry",halted=sim=="pause";
                            deskBand["link"]=new Map{{"route","direct"},{"running",!retry && !halted},
                                {"ack",0},{"state",retry?"ERROR":halted?"OFF":sim=="dial"?"STARTING":"LINKED"},
                                {"end",halted?"exit":null},{"error",retry?"BAND_DIAL_TIMEOUT":null},
                                {"previous_end",new Map{{"reason",halted?"exit":"RECEIPT_LOST"},{"ack",536},{"at",1700000000}}}};
                            deskBand["resume"]=new Map{{"eligible",true},{"enabled",true},{"service",true},
                                 {"paused",halted},{"waiting",retry},{"connecting",sim=="dial"}};
                        }
                    }
                }
                if(probe && exampleBand){
                    output["band"]=new Map{{"authenticated",false},{"installed",false},
                        {"devices",new Map[]{new Map{{"device_id","1234567812345678"},{"name","小米手环 9 NFC"},
                            {"paired",false},{"connected",true},{"remembered",false},{"saved",false}}}}};
                }
                if(probe && exampleSweep){
                    var band=output["band"] as Map;
                    band["link"]=new Map{{"running",true},{"fresh",true},{"route","phone"},{"version",13},
                        {"state","ACK"},{"last_event","state"},{"ack",52},{"frames",1147},{"light","held"},
                        {"advancing",true},{"frame_run_sec",205},{"active_pack","orbit-v8"},
                        {"observed_sec",1420},{"hides",1},{"gaps",1},{"missed_callbacks",1},
                        {"reopen_attempts",1},{"recoveries",1},{"failed_hides",1},{"failed_hide_ms",32},
                        {"refresh_waits",new Map{{"count",1},{"settle_ms",24},{"next_ms",3414}}},
                        {"incidents",new Map[]{
                            new Map{{"kind","gap"},{"offset_ms",62300},{"phase_ms",63300},{"gap_ms",7200},{"new_frames_ms",2560}},
                            new Map{{"kind","timeout"},{"offset_ms",234580},{"phase_ms",235580},{"new_frames_ms",8340}},
                            new Map{{"kind","hide"},{"offset_ms",1053020},{"phase_ms",1054020},{"failed_ms",32},
                                {"request_ms",15220},{"new_frames_ms",19250}}}},
                        {"sweep",new Map{{"stage","active"},{"count",3},{"target",4},{"max_ms",230}}}};
                }
            }
        } catch {output=Error("WORKER_FAILED");}
        if(IsDisposed || id<0 || browser.CoreWebView2==null || browser.CoreWebView2.Source!=Home)return;
        output["id"]=id;browser.CoreWebView2.PostWebMessageAsJson(Json().Serialize(output));
    }
    // The community package contains our own model. A user may keep the
    // unmodified product photos locally. Accept just these two known PNGs,
    // never arbitrary paths, arbitrary file sizes or new web origins.
    internal static byte[] LocalFinish(bool silver){
        string name=silver?"space-silver.png":"flash-yellow.png";
        int length=silver?82700:69563;
        string digest=silver?"441D60E250CE722F1424862F3BCB3C827CB3796C392A26D172D174F3DB00365E":
            "97E049A58541AE356EE6364CACA8BD6997DBBC233D336F82DD6AFC4F97380691";
        try{
            string root=OrbitFolders.User("Finishes");
            string path=Path.Combine(root,name);
            if(!File.Exists(path))return null;
            for(var p=new DirectoryInfo(root);p!=null && p.Parent!=null;p=p.Parent)
                if((p.Attributes&FileAttributes.ReparsePoint)!=0)return null;
            var info=new FileInfo(path);
            if(info.Length!=length||(info.Attributes&FileAttributes.ReparsePoint)!=0)return null;
            using(var data=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read))
            using(var read=new BinaryReader(data))
            using(var hash=System.Security.Cryptography.SHA256.Create()){
                var bytes=read.ReadBytes(length+1);
                return bytes.Length==length && BitConverter.ToString(hash.ComputeHash(bytes)).Replace("-","")==digest?bytes:null;
            }
        }catch(IOException){}catch(UnauthorizedAccessException){}catch(System.Security.SecurityException){}
        return null;
    }
    static async Task OptionalArt(CoreWebView2 web){
        // Virtual-host folder mapping can serve files ahead of resource events.
        // Expose only byte-verified PNG data to this local top-level document.
        var assets=new Map();
        foreach(bool silver in new[]{false,true}){
            var png=LocalFinish(silver);
            if(png!=null)assets[silver?"silver":"yellow"]="data:image/png;base64,"+Convert.ToBase64String(png);
        }
        if(assets.Count>0){
            var json=new JavaScriptSerializer{MaxJsonLength=320000}.Serialize(assets);
            await web.AddScriptToExecuteOnDocumentCreatedAsync(
                "if(top===self&&location.href==='"+Home+"')Object.defineProperty(window,'orbitFinishes',{value:Object.freeze("+json+")});");
        }
    }
    static string ExamplePack(){
        string scene=Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE");
        return scene=="legacy"?"amber-cat":scene=="speaking"?"tidal-byte":"orbit-v8";
    }
    async Task<bool> CaptureOnline(CoreWebView2 web){
        foreach(string page in new[]{"devices","voice","call-trace","keys","diag","audio-route"}){
            string js=(page=="call-trace"?"document.getElementById('call-trace').scrollIntoView({block:'center',behavior:'instant'})":
                page=="audio-route"?"document.querySelector('#dock-jump').click()":
                "document.querySelector('[data-page="+page+"]').click()");
            await web.ExecuteScriptAsync(js);
            await Task.Delay(320);
            if(await web.ExecuteScriptAsync(
                "(function(){var m=document.querySelector('main'),c=document.getElementById('call-trace');"+
                "return m.scrollWidth<=m.clientWidth+2&&"+(page=="call-trace"?
                    "!c.hidden&&c.getBoundingClientRect().top>=0&&c.getBoundingClientRect().bottom<=innerHeight+2":"true")+"})()")!="true")
                return false;
            using(var stream=new FileStream(Path.ChangeExtension(snapshotPath,"online-"+page+".png"),FileMode.CreateNew,FileAccess.Write))
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
        }
        await web.ExecuteScriptAsync("document.querySelector('[data-page=overview]').click()");
        return true;
    }
    async Task<bool> CaptureDetails(CoreWebView2 web,string page){
        string[][] areas={
            new[]{"devices","first-band","#first-band"},
            new[]{"devices","pc-auth-help","#pc-auth-help"},
            new[]{"devices","pc-recovery","#pc-recovery"},
            new[]{"devices","pc-desk-recovery","#pc-desk-recovery"},
            new[]{"devices","app-install","#step-install"},
            new[]{"devices","band-experiment",".preview-release"},
            new[]{"voice","voice-activity","#mic-info"},
            new[]{"keys","keys-work","#follow-work"},
            new[]{"faces","choose-pack","#packs"},
            new[]{"diag","release-options","#release-options"},
            new[]{"diag","diagnostics","#check-traffic"},
            new[]{"incident-history","incident-recent","#incidents li:first-child"},
            new[]{"incident-history","incident-last","#incidents li:last-child"},
            new[]{"diag","check-desktop","#verify-desktop"},
            new[]{"diag","about","#about"},
            new[]{"setup-guide","guide-last","#guide-keys"},
            new[]{"plugin-guide","plugin-manual","#plugin-manual"},
            new[]{"recipe","recipe-full","#recipe-text"}
        };
        foreach(var a in areas){
            if(page!=a[0])continue;
            string get="document.querySelector('"+a[2]+"')";
            string show="(function(){var o="+get+";if(!o||o.hidden||o.getClientRects().length===0)return false;"+
                "if(o.tagName==='DETAILS')o.open=true;o.scrollIntoView({block:'center',behavior:'instant'});return true})()";
            if(await web.ExecuteScriptAsync(show)!="true")return false;
            await Task.Delay(180);
            string valid="(function(){var o="+get+",r=o.getBoundingClientRect();"+
                "return r.bottom>30&&r.top<innerHeight-5&&r.right<=innerWidth+1&&r.left>=-1})()";
            if(await web.ExecuteScriptAsync(valid)!="true")return false;
            using(var stream=new FileStream(Path.ChangeExtension(snapshotPath,a[1]+".png"),FileMode.CreateNew,FileAccess.Write))
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
            await web.ExecuteScriptAsync("(function(){var o="+get+";if(o.tagName==='DETAILS')o.open=false;"+
                "var area=o.closest('dialog,main');if(area)area.scrollTo({top:0,behavior:'instant'})})()");
        }
        return true;
    }
    async Task<bool> CaptureFaces(CoreWebView2 web){
        await web.ExecuteScriptAsync("document.querySelector('[data-page=faces]').click()");
        foreach(var state in new[]{"idle","thinking","working","waiting","done","interrupted"}){
            string select="document.querySelector('#states button[data-state="+state+"]')";
            bool clicked=false,ready=false;
            for(int j=0;j<52&&!ready;j++){
                if(!clicked){
                    clicked=await web.ExecuteScriptAsync("(function(){var b="+select+",p=document.getElementById('play');"+
                        "if(!b||b.disabled||p.disabled)return false;if(p.title==='暂停动画')p.click();b.click();return true})()")=="true";
                }else ready=await web.ExecuteScriptAsync("(function(){var p=document.getElementById('frame'),q=document.getElementById('preview-eyes');"+
                    "return "+select+".getAttribute('aria-pressed')==='true'&&!p.hidden&&!q.hidden&&p.complete&&q.complete&&p.naturalWidth===192&&p.naturalHeight===490&&"+
                    "p.src===q.src&&document.querySelector('main').scrollWidth<=document.querySelector('main').clientWidth+2})()")=="true";
                await Task.Delay(100);
            }
            if(!ready)return false;
            using(var stream=new FileStream(Path.ChangeExtension(snapshotPath,"face-"+state+".png"),FileMode.CreateNew,FileAccess.Write))
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
        }
        if(exampleDesktop){
            string match="(function(){var p=document.querySelector('#packs [data-pack-id=\\\""+ExamplePack()+"\\\"]'),"+
                "r=document.getElementById('pack-receipt');if(!p||p.hidden||!r)return false;"+
                "r.scrollIntoView({block:'center',behavior:'instant'});"+
                "return "+(ExamplePack()=="amber-cat"?"r.textContent.includes('一套表情')&&p.textContent==='电脑'":
                "r.textContent.includes('手环已确认')&&p.textContent==='已同步'")+";})()";
            if(await web.ExecuteScriptAsync(match)!="true")return false;
            await Task.Delay(230);
            using(var stream=new FileStream(Path.ChangeExtension(snapshotPath,"online-packs.png"),FileMode.CreateNew,FileAccess.Write))
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
        }
        return true;
    }
    async Task<bool> CaptureModel(CoreWebView2 web){
        const string prefix="(()=>{const $=id=>document.getElementById(id),c=document.querySelector('#model-space canvas');";
        const string end="})()";
        const string check="return $('model-stage').open && c && c.width>100 && c.height>100 && document.querySelectorAll('.dock-canvas').length===1 && $('model-stage').scrollWidth<=$('model-stage').clientWidth+1 && $('model-tools').getBoundingClientRect().bottom<=innerHeight && ";
        var shots=new[]{
            new[]{"model-front","$('model-open').click();$('model-reset').click();","c.dataset.angle==='0' && c.dataset.cover==='0'"},
            new[]{"model-side","c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true}));","c.dataset.angle==='90'"},
            new[]{"model-back","c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true}));","Math.abs(+c.dataset.angle)===180"},
            new[]{"model-hinge","c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true}));$('stage-visor').click();","c.dataset.angle==='-90' && c.dataset.cover==='90'"},
            new[]{"model-visor","$('model-reset').click();","c.dataset.angle==='0' && c.dataset.cover==='90'"},
            new[]{"model-silver","$('model-silver').click();$('stage-visor').click();","c.dataset.kind==='silver' && c.dataset.cover==='0'"},
            new[]{"model-macro","$('model-zoom').value='135';$('model-zoom').dispatchEvent(new Event('input'));c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}));","c.dataset.angle==='-15' && c.dataset.kind==='silver'"},
        };
        if(await web.ExecuteScriptAsync(prefix+"return $('dock-model').dataset.model==='live' && !$('model-actions').hidden;"+end)!="true")return false;
        foreach(var shot in shots){
            await web.ExecuteScriptAsync(prefix+shot[1]+end);
            string query=prefix+check+shot[2]+";"+end;
            bool ok=false;
            for(int w=0;w<42;w++){
                await Task.Delay(90);
                if(await web.ExecuteScriptAsync(query)=="true"){ok=true;break;}
            }
            if(!ok)return false;
            await Task.Delay(220);
            using(var s=new FileStream(Path.ChangeExtension(snapshotPath,shot[0]+".png"),FileMode.CreateNew,FileAccess.Write))
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,s);
        }
        await web.ExecuteScriptAsync(prefix+"$('model-zoom').value='100';$('model-zoom').dispatchEvent(new Event('input'));$('model-turn').click();"+end);
        await Task.Delay(4250);
        if(await web.ExecuteScriptAsync(prefix+check+"(c.dataset.angle==='-15'||c.dataset.angle==='75');"+end)!="true")return false;
        await web.ExecuteScriptAsync(prefix+"$('model-close').click();"+end);
        await Task.Delay(250);
        return await web.ExecuteScriptAsync(prefix+"return !$('model-stage').open && !!document.querySelector('#dock-model canvas');"+end)=="true";
    }
    async Task RenderTest(CoreWebView2 web){
        try{
            for(int i=0;i<50 && !gotStatus;i++)await Task.Delay(200);
            await Task.Delay(480);
            for(int wait=0;wait<38;wait++){
                if(await web.ExecuteScriptAsync("Array.from(document.fonts).some(f=>f.family.includes('Orbit MiSans')&&f.status==='loaded')")=="true")break;
                if(wait==37){resultCode=36;return;}
                await Task.Delay(100);
            }
            bool checkModel=Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE")=="model";
            for(int tries=0;tries<(checkModel?80:12);tries++){
                string state=await web.ExecuteScriptAsync("document.getElementById('dock-model').dataset.model||''");
                if(state=="\"live\"" || state=="\"fallback\"")break;
                await Task.Delay(100);
            }
            bool silver=Environment.GetEnvironmentVariable("ORBIT_TEST_COLOR")=="silver";
            if(silver)await web.ExecuteScriptAsync("document.getElementById('finish-silver').click()");
            for(int i=0;i<24;i++){
                if(await web.ExecuteScriptAsync("['dock-shell','dock-eyes'].every(id=>document.getElementById(id).naturalWidth>0)")=="true")break;
                await Task.Delay(75);
            }
            bool localPhoto=LocalFinish(silver)!=null;
            string checkShell=localPhoto?"b.getAttribute('src')===window.orbitFinishes."+(silver?"silver":"yellow"):
                "b.src.endsWith('"+(silver?"space-silver":"flash-yellow")+".png')";
            if(Environment.GetEnvironmentVariable("ORBIT_TEST_PHOTOS")=="1" && !localPhoto){resultCode=33;return;}
            bool visual=await web.ExecuteScriptAsync(
                "(function(){var b=document.getElementById('dock-shell'),a=document.getElementById('dock-eyes');"+
                "return b.naturalWidth===800&&b.naturalHeight===800&&a.naturalWidth===192&&a.naturalHeight===490&&"+
                checkShell+"&&"+
                "document.getElementById('finish-"+(silver?"silver":"yellow")+"').getAttribute('aria-pressed')==='true';})()")=="true";
            if(!visual)resultCode=31;
            bool valid=visual && gotStatus && await web.ExecuteScriptAsync(
                "document.querySelectorAll('[data-page]').length >= 6 && document.querySelector('#overview').offsetHeight>100 && document.documentElement.scrollWidth<=innerWidth+2")=="true";
            bool all=Environment.GetEnvironmentVariable("ORBIT_TEST_PAGES")=="1";
            bool expressions=Environment.GetEnvironmentVariable("ORBIT_TEST_EXPRESSIONS")=="1";
            var pages=all?new[]{"overview","devices","install-meter","voice","keys","faces","recipe","diag","audio-settings","new-dock",PhoneKit.Included?"phone-bridge":"pc-check","link-data","incident-history","history-controls","setup-guide","plugin-guide"}:new[]{"overview"};
            for(int i=0;i<pages.Length;i++){
                if(i>0){
                    if(exampleDesktop){
                        exampleDesktop=false;
                        await web.ExecuteScriptAsync("document.getElementById('refresh').click()");
                        for(int s=0;s<30;s++){
                            if(await web.ExecuteScriptAsync("document.getElementById('owner-entry').hidden===false||document.getElementById('phone-bridge').hidden===false")=="true")break;
                            await Task.Delay(120);
                        }
                    }
                    exampleSweep=pages[i]=="link-data" || pages[i]=="incident-history";
                    exampleBand=pages[i]=="history-controls";
                    if(exampleBand){
                        await web.ExecuteScriptAsync("document.querySelector('[data-page=devices]').click()");
                        for(int j=0;j<55;j++){
                            string checkedHistory=await web.ExecuteScriptAsync(
                                "(function(){var d=document.getElementById('device'),r=document.getElementById('band-history-result');"+
                                "if(!r.hidden&&r.textContent.includes('7 次'))return true;"+
                                "if(d.value!=='1234567812345678'&&Array.from(d.options).some(o=>o.value==='1234567812345678')){d.value='1234567812345678';d.dispatchEvent(new Event('change'));}"+
                                "if(d.value==='1234567812345678'){var c=document.getElementById('band-history');if(!c.disabled)c.click();}"+
                                "else if(!document.getElementById('refresh').disabled)document.getElementById('refresh').click();return false;})()");
                            if(checkedHistory=="true")break;
                            await Task.Delay(155);
                        }
                    }
                    if(exampleSweep || pages[i]=="setup-guide"){
                        // This status example is confined to the read-only hidden render harness.
                        for(int j=0;j<45;j++){
                            string present=await web.ExecuteScriptAsync(
                                "(function(){var p=document.getElementById('sweep-note');"+
                                "if(p.textContent.includes('3 / 6')==="+(exampleSweep?"true":"false")+")return true;"+
                                "if(!document.getElementById('refresh').disabled)document.getElementById('refresh').click();return false;})()");
                            if(present=="true")break;
                            await Task.Delay(155);
                        }
                    }
                    await web.ExecuteScriptAsync(pages[i]=="link-data"?
                        "document.getElementById('phone-bridge').open=false;document.querySelector('[data-page=devices]').click();"+
                        "document.getElementById('link-title').textContent='轮测示例 · 模拟回执';"+
                        "document.getElementById('notice').hidden=true;document.querySelector('#cancel-faces').parentElement.scrollIntoView({block:'start',behavior:'instant'})":
                        pages[i]=="history-controls"?
                        "document.getElementById('page-title').textContent='蓝牙验证示例 · 模拟记录';"+
                        "document.getElementById('notice').hidden=true;document.getElementById('history-controls').scrollIntoView({block:'center'})":
                        pages[i]=="incident-history"?
                        "document.querySelector('[data-page=diag]').click();document.getElementById('notice').hidden=true;"+
                        "document.getElementById('incident-title').textContent='中断记录示例 · 模拟回执';"+
                        "var h=document.getElementById('incident-history');h.open=true;h.scrollIntoView()":
                        pages[i]=="install-meter"?
                        "document.querySelector('[data-page=devices]').click();document.getElementById('step-install').scrollIntoView({block:'center'});"+
                        "document.getElementById('install-meter').hidden=false;document.getElementById('install-progress').max=1944;"+
                        "document.getElementById('install-progress').value=1280;document.getElementById('install-upload').textContent='示例 · 已发送 1280 / 1944 包 · 65%'":
                        pages[i]=="setup-guide"?
                        "document.getElementById('notice').hidden=true;document.querySelector('[data-page=overview]').click();document.getElementById('open-guide').click()":
                        pages[i]=="plugin-guide"?
                        "document.getElementById('guide-keys').click();document.getElementById('codex-plugin').click()":
                        pages[i]=="recipe"?
                        "document.getElementById('prompt').click()":
                        pages[i]=="new-dock"?
                        "var nd=document.getElementById('new-dock');nd.open=true;nd.scrollIntoView({block:'center'})":
                        pages[i]=="pc-check"?
                        "document.querySelector('[data-page=devices]').click();document.getElementById('pc-check').scrollIntoView({block:'center'})":
                        pages[i]=="phone-bridge"?
                        "document.querySelector('[data-page=devices]').click();var d=document.getElementById('phone-bridge');d.open=true;d.scrollIntoView()":
                        pages[i]=="audio-settings"?
                        "document.querySelector('#dock-jump').click()":"document.querySelector('[data-page="+pages[i]+"]').click()");
                    await web.ExecuteScriptAsync("document.getElementById('notice').hidden=true");
                    await Task.Delay(pages[i]=="faces"?1700:250);
                    if(pages[i]=="recipe"){
                        for(int j=0;j<30 && await web.ExecuteScriptAsync("document.getElementById('recipe').open")!="true";j++)
                            await Task.Delay(160);
                        if(await web.ExecuteScriptAsync(
                            "(function(){var t=document.getElementById('recipe-theme');t.value='薄荷绿的眼眸，思考时微微抬眼';"+
                            "t.dispatchEvent(new Event('input'));return t.offsetWidth>100&&document.getElementById('recipe-text').value.includes(t.value);})()")!="true")
                            {valid=false;resultCode=30;}
                    }
                }
                string check=await web.ExecuteScriptAsync("(function(){var p=document.getElementById('"+pages[i]+"'),m=document.querySelector('main');"+
                    "if(p.tagName==='DIALOG'){var rect=p.getBoundingClientRect();return p.open&&rect.top>=0&&rect.bottom<=innerHeight+1&&p.scrollWidth<=p.clientWidth+2;}"+
                    "if(p.id==='audio-settings'){var b=document.getElementById('scan-docks').getBoundingClientRect();return b.top>=0&&b.bottom<=innerHeight&&m.scrollWidth<=m.clientWidth+2;}"+
                    "if(p.id==='new-dock'){var f=document.getElementById('pair-new-dock').getBoundingClientRect();return p.open&&f.top>=0&&f.bottom<=innerHeight&&m.scrollWidth<=m.clientWidth+2;}"+
                    "if(p.id==='pc-check'){var v=document.getElementById('owner-band'),z=v.getBoundingClientRect();return !p.hidden&&!v.hidden&&z.width>100&&z.top>=0&&z.bottom<=innerHeight&&p.scrollWidth<=p.clientWidth+2&&m.scrollWidth<=m.clientWidth+2;}"+
                    "if(p.id==='phone-bridge'){var c=document.getElementById('link-phone').getBoundingClientRect();return !p.hidden&&p.open&&c.width>0&&c.top>=0&&c.bottom<=innerHeight&&m.scrollWidth<=m.clientWidth+2;}"+
                    "if(p.id==='history-controls'){var d=document.getElementById('band-history-result'),a=d.getBoundingClientRect();"+
                    "return !p.hidden&&!d.hidden&&d.textContent.includes('7 次')&&a.top>=0&&a.bottom<=innerHeight&&m.scrollWidth<=m.clientWidth+2;}"+
                    "if(p.id==='incident-history'){var rows=document.getElementById('incidents');"+
                    "var readable=Array.from(rows.children).every(o=>{o.scrollIntoView({block:'center',behavior:'instant'});var r=o.getBoundingClientRect();"+
                    "return r.height>0&&r.top>=-1&&r.bottom<=m.getBoundingClientRect().bottom+1;});p.scrollIntoView({block:'start',behavior:'instant'});"+
                    "return p.open&&!p.hidden&&rows.children.length===3&&readable&&m.scrollWidth<=m.clientWidth+2;}"+
                    "if(p.id==='link-data'){var o=document.getElementById('cancel-faces'),s=document.getElementById('send-states');"+
                    "return !p.hidden&&!o.hidden&&!o.disabled&&o.getBoundingClientRect().top>=0&&s.getBoundingClientRect().bottom<=m.getBoundingClientRect().bottom+1&&"+
                    "s.children[4].dataset.current==='active'&&document.getElementById('sweep-note').textContent.includes('3 / 6')&&m.scrollWidth<=m.clientWidth+2;}"+
                    "if(p.id==='install-meter'){var r=p.getBoundingClientRect(),bar=document.getElementById('install-progress');"+
                    "return !p.hidden&&r.top>=0&&r.bottom<=innerHeight&&bar.offsetWidth>=200&&bar.value===1280&&bar.max===1944&&"+
                    "p.scrollWidth<=p.clientWidth+2&&m.scrollWidth<=m.clientWidth+2&&getComputedStyle(p).pointerEvents==='auto'&&p.parentElement.classList.contains('feedback')&&getComputedStyle(p.parentElement).position==='sticky';}"+
                    "if(p.hidden||p.offsetHeight<80||m.scrollWidth>m.clientWidth+2)return false;"+
                    "return p.id!=='overview'||innerWidth<715||innerHeight<510||p.getBoundingClientRect().bottom<=innerHeight+1;})()");
                if(check!="true" && valid){valid=false;resultCode=10+i;}
                if(snapshotPath!=null){
                    string path=i==0?snapshotPath:Path.ChangeExtension(snapshotPath,pages[i]+".png");
                    using(var stream=new FileStream(path,FileMode.CreateNew,FileAccess.Write)){
                        await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
                    }
                }
                if(i==0 && checkModel && snapshotPath!=null && !await CaptureModel(web)){valid=false;resultCode=61;}
                if(snapshotPath!=null && Environment.GetEnvironmentVariable("ORBIT_TEST_DETAILS")=="1" &&
                   !await CaptureDetails(web,pages[i])){valid=false;resultCode=40+i;}
                if(i==0 && exampleDesktop && snapshotPath!=null && !String.IsNullOrEmpty(Environment.GetEnvironmentVariable("ORBIT_TEST_RESUME"))){
                    string expect=Environment.GetEnvironmentVariable("ORBIT_TEST_RESUME");
                    string phase=expect=="dial"?"bluetooth":expect=="receipt"?"receipt":"";
                    string verify=phase==""?"!r.hidden&&!r.disabled&&a.hidden":"!a.hidden&&a.dataset.phase==='"+phase+"'&&r.hidden";
                    if(await web.ExecuteScriptAsync("(()=>{const r=document.getElementById('home-resume'),a=document.getElementById('band-confirm');return "+verify+";})()")!="true"){
                        valid=false;resultCode=47;
                    }
                    await web.ExecuteScriptAsync("document.querySelector('[data-page=devices]').click();");
                    await Task.Delay(400);
                    if(await web.ExecuteScriptAsync("(()=>{const w=document.querySelector('main'),s=document.getElementById('auto-band');return !s.closest('.return-row').hidden&&s.checked&&w.scrollWidth<=w.clientWidth+2;})()")!="true"){
                        valid=false;resultCode=48;
                    }
                    using(var stream=new FileStream(Path.ChangeExtension(snapshotPath,"rejoin.png"),FileMode.CreateNew,FileAccess.Write))
                        await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
                }
                if(i==0 && exampleDesktop && snapshotPath!=null && !String.IsNullOrEmpty(Environment.GetEnvironmentVariable("ORBIT_TEST_MOTION"))){
                    await web.ExecuteScriptAsync("document.querySelector('[data-page=devices]').click();document.getElementById('notice').hidden=true;");
                    await Task.Delay(300);
                    bool older=Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE")=="prior";
                    await web.ExecuteScriptAsync("document.getElementById('gesture-row').scrollIntoView({block:'nearest',behavior:'instant'})");
                    await Task.Delay(130);
                    if(await web.ExecuteScriptAsync(
                        "(function(){var row=document.getElementById('gesture-row'),m=document.querySelector('main'),b=row.getBoundingClientRect();"+
                        "return !row.hidden&&b.width>100&&b.top>=0&&b.bottom<=innerHeight+1&&m.scrollWidth<=m.clientWidth+2&&"+
                        (older?"!document.getElementById('gesture-upgrade').hidden&&document.getElementById('gesture-control').disabled":
                         "!document.getElementById('receipt-status').hidden")+";})()")!="true"){valid=false;resultCode=37;}
                    using(var stream=new FileStream(Path.ChangeExtension(snapshotPath,"gesture.png"),FileMode.CreateNew,FileAccess.Write)){
                        await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,stream);
                    }
                    if(older){
                        await web.ExecuteScriptAsync("document.getElementById('gesture-upgrade').click()");
                        await Task.Delay(350);
                        foreach(string panel in new[]{"upgrade-choice","key-test"}){
                            bool keyPage=panel=="key-test";
                            if(keyPage)await web.ExecuteScriptAsync("document.querySelector('[data-page=keys]').click()");
                            string elem=keyPage?"test-key":"quick-upgrade";
                            await Task.Delay(200);
                            string query="document.getElementById('"+elem+"')";
                            await web.ExecuteScriptAsync(query+".scrollIntoView({block:'center',behavior:'instant'})");
                            await Task.Delay(150);
                            if(await web.ExecuteScriptAsync("(()=>{const e="+query+",m=document.querySelector('main'),b=e.getBoundingClientRect();"+
                                "return !e.disabled&&!e.hidden&&b.top>=0&&b.bottom<=innerHeight+1&&b.width>35&&m.scrollWidth<=m.clientWidth+2;})()")!="true"){
                                valid=false;resultCode=keyPage?50:49;
                            }
                            using(var s=new FileStream(Path.ChangeExtension(snapshotPath,panel+".png"),FileMode.CreateNew,FileAccess.Write))
                                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,s);
                        }
                    }
                    await web.ExecuteScriptAsync("document.querySelector('[data-page=overview]').click()");
                }
                if(i==0 && expressions && exampleDesktop && snapshotPath!=null && !await CaptureOnline(web)){valid=false;resultCode=35;}
                if(i==0 && expressions && snapshotPath!=null && !await CaptureFaces(web)){valid=false;resultCode=32;}
                if(pages[i]=="history-controls"){
                    exampleBand=false;
                    await web.ExecuteScriptAsync("if(!document.getElementById('refresh').disabled)document.getElementById('refresh').click()");
                    for(int j=0;j<40;j++){
                        if(await web.ExecuteScriptAsync("document.getElementById('device').value!=='1234567812345678'")=="true")break;
                        await Task.Delay(150);
                    }
                }
                if(pages[i]=="new-dock")await web.ExecuteScriptAsync("document.getElementById('new-dock').open=false");
                if(pages[i]=="install-meter")await web.ExecuteScriptAsync("document.getElementById('install-meter').hidden=true");
                if(pages[i]=="recipe")await web.ExecuteScriptAsync("document.getElementById('recipe').close()");
            }
            if(valid && await web.ExecuteScriptAsync("window.orbitQAErrors===0")!="true"){valid=false;resultCode=34;}
            if(valid)resultCode=0;
        } catch { resultCode=5; }
        finally{Close();}
    }
    static int TestingSize(string name,int maximum){
        int n;
        return Int32.TryParse(Environment.GetEnvironmentVariable("ORBIT_TEST_"+name),out n) && n>=360 && n<=maximum?n:0;
    }
    Desk(bool testing,string output,bool openBandSettings,bool quiet) {
        probe=testing;snapshotPath=output;bandSettings=openBandSettings;quietWindow=quiet;
        AwaitUpdateStartup();
        var scene=probe?Environment.GetEnvironmentVariable("ORBIT_TEST_SCENE"):"";
        exampleDesktop=probe && (scene=="live" || scene=="speaking" || scene=="legacy" || scene=="prior" || scene=="model" || scene=="offline" || scene=="mic-busy" || scene=="speaker-busy");
        var lifetime=Stopwatch.StartNew();
        speakerFlow=new SpeakerFlow(new WindowsSpeaker(),()=>lifetime.ElapsedMilliseconds,ActivePairWindow);
        speakerExpiry.Interval=90000;
        speakerExpiry.Tick+=(s,e)=>{speakerExpiry.Stop();speakerFlow.Clear();};
        FormClosed+=(s,e)=>speakerExpiry.Dispose();
        Text="星眸桌搭 · Orbit Desk";
        Font=Night.Type(10f);
        Night.Apply(this);
        StartPosition=FormStartPosition.CenterScreen;
        float scale;
        using(var screen=Graphics.FromHwnd(IntPtr.Zero))scale=Math.Max(1f,screen.DpiX/96f);
        var area=Screen.PrimaryScreen.WorkingArea;
        MinimumSize=new Size(Math.Min(area.Width,(int)(604*scale)),Math.Min(area.Height,(int)(468*scale)));
        Size=new Size(Math.Min(area.Width-32,(int)(1208*scale)),Math.Min(area.Height-32,(int)(810*scale)));
        BackColor=Night.Background;ForeColor=Night.Ink;
        browser.DefaultBackgroundColor=Color.Black;
        if(probe){
            int w=TestingSize("WIDTH",1920),h=TestingSize("HEIGHT",1440);
            if(w>0 && h>0){MinimumSize=Size.Empty;ClientSize=new Size((int)(scale*w),(int)(scale*h));}
            ShowInTaskbar=false;Opacity=0;StartPosition=FormStartPosition.Manual;
            Location=new Point(SystemInformation.VirtualScreen.Left-Width-200,SystemInformation.VirtualScreen.Top-Height-200);
            deadline.Interval=Environment.GetEnvironmentVariable("ORBIT_TEST_EXPRESSIONS")=="1"?72000:32000;deadline.Tick+=(s,e)=>{deadline.Stop();Close();};deadline.Start();
        }
        browser.Dock=DockStyle.Fill;Controls.Add(browser);
        Shown+=async(o,e)=>{
            try {
                var dir=OrbitFolders.User("Interface");
                var env=await CoreWebView2Environment.CreateAsync(null,dir);
                await browser.EnsureCoreWebView2Async(env);
                var web=browser.CoreWebView2;
                web.SetVirtualHostNameToFolderMapping("orbit.local",Path.Combine(Root,"ui"),CoreWebView2HostResourceAccessKind.Deny);
                // The local virtual host serves files directly, before resource filters.
                // Deliver the bundled model and font as read-only memory to this page only.
                web.DOMContentLoaded+=(s,e2)=>{
                    if(web.Source!=Home)return;
                    try{
                        using(var model=typeof(Desk).Assembly.GetManifestResourceStream("Orbit.Model")){
                            if(model!=null && model.Length>28 && model.Length<10*1024*1024){
                                using(var shared=env.CreateSharedBuffer((ulong)model.Length)){
                                    using(var stream=shared.OpenStream())model.CopyTo(stream);
                                    web.PostSharedBufferToScript(shared,CoreWebView2SharedBufferAccess.ReadOnly,"\"OrbitModel\"");
                                }
                            }
                        }
                    }catch{ /* Keep the static shell even if 3D graphics are unavailable. */ }
                    try{
                        using(var font=typeof(Desk).Assembly.GetManifestResourceStream("Orbit.MiSansVF")){
                            if(font==null || font.Length!=20093424)return;
                            using(var shared=env.CreateSharedBuffer((ulong)font.Length)){
                                using(var outputStream=shared.OpenStream())font.CopyTo(outputStream);
                                web.PostSharedBufferToScript(shared,CoreWebView2SharedBufferAccess.ReadOnly,"\"MiSansVF\"");
                            }
                        }
                    }catch{ /* Unsupported runtime can still display the system fallback. */ }
                };
                await OptionalArt(web);
                if(probe)await web.AddScriptToExecuteOnDocumentCreatedAsync(
                    "window.orbitQAErrors=0;const mark=()=>{window.orbitQAErrors++};"+
                    "addEventListener('error',mark,true);addEventListener('unhandledrejection',mark);"+
                    "const report=console.error.bind(console);console.error=(...args)=>{mark();report(...args)};");
                web.Settings.AreDevToolsEnabled=false;web.Settings.AreHostObjectsAllowed=false;
                web.Settings.AreDefaultContextMenusEnabled=false;web.Settings.IsPasswordAutosaveEnabled=false;
                web.Settings.IsGeneralAutofillEnabled=false;web.IsMuted=true;
                web.NavigationStarting+=(s,a)=>{if(a.Uri!=Home)a.Cancel=true;};
                web.NewWindowRequested+=(s,a)=>{a.Handled=true;};
                web.LaunchingExternalUriScheme+=(s,a)=>{a.Cancel=true;};
                web.PermissionRequested+=(s,a)=>{a.State=CoreWebView2PermissionState.Deny;};
                web.DownloadStarting+=(s,a)=>{a.Cancel=true;};
                web.WebMessageReceived+=Receive;
                if(!probe){
                    var path=Path.Combine(OrbitFolders.User("standby-state"),"status.json");
                    VoicePulse.Attach(this,path,()=>web.Source==Home,()=>web.PostWebMessageAsJson("{\"event\":\"voiceChanged\"}"));
                    // Surface a new automatic dial immediately even if the six-second
                    // refresh has just run. A timer tick can only ask for status.
                    bool joining=Present(JoinKey);
                    long lastBandWrite=0;
                    string bandSignal=null;
                    var healthPath=DirectFile("health.json");
                    var joinPulse=new System.Windows.Forms.Timer{Interval=350};
                    joinPulse.Tick+=(sender,eventArgs)=>{
                        if(IsDisposed || Disposing || !Visible || WindowState==FormWindowState.Minimized || web.Source!=Home)return;
                        bool current=Present(JoinKey);
                        bool changed=current!=joining;
                        joining=current;
                        try{
                            long ticks=File.GetLastWriteTimeUtc(healthPath).Ticks;
                            if(ticks!=lastBandWrite){
                                string next=BandRecovery.Signal(DirectRecord());
                                if(bandSignal!=null && next!=bandSignal)changed=true;
                                lastBandWrite=ticks;
                                bandSignal=next;
                            }
                        }catch(IOException){}catch(UnauthorizedAccessException){}
                         catch(ArgumentException){}catch(InvalidOperationException){}
                        if(!changed)return;
                        try{web.PostWebMessageAsJson("{\"event\":\"bandChanged\"}");}catch(InvalidOperationException){}
                    };
                    FormClosed+=(sender,eventArgs)=>joinPulse.Dispose();
                    joinPulse.Start();
                    if(bandSettings){
                        bool pending=true;
                        web.NavigationCompleted+=(s,e2)=>{
                            if(pending && e2.IsSuccess && web.Source==Home){
                                pending=false;
                                web.PostWebMessageAsJson("{\"event\":\"showBandSettings\"}");
                            }
                        };
                    }
                }
                if(probe)web.NavigationCompleted+=async(s,a)=>{if(a.IsSuccess)await RenderTest(web);else Close();};
                web.Navigate(Home);
            }catch{Controls.Clear();Controls.Add(new Label{Text="无法加载桌搭界面。请检查安装文件和 Microsoft Edge WebView2 运行时。",AutoSize=true,Left=32,Top=36});}
        };
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")]static extern bool SetProcessDPIAware();
    [STAThread] static int Main(string[] args){
        SetProcessDPIAware();
        if(args.Length==1 && args[0]=="--render-test"){
            try{OrbitFolders.PrepareRender();}catch{return 17;}
        }
        if(!OrbitFolders.Ready()){
            if(args.Length==0)MessageBox.Show("找不到 Windows 本地应用数据目录。请检查当前登录账号的 LOCALAPPDATA 设置，再打开星眸桌搭。","星眸桌搭");
            return 17;
        }
        if(args.Length==1 && args[0]=="--watch-band")return WatchBand();
        if(args.Length==1 && args[0]=="--resume-band"){
            // Explicit single-device shortcut. It can never install or upgrade.
            var reply=ResumeSaved(null,false,false);
            return BandVault.DirectStart(reply)?0:TextOf(reply,"error")=="BUSY"?4:
                   TextOf(reply,"error")=="SELECT_DEVICE"?5:TextOf(reply,"error")=="OTHER_MANAGER"?6:
                   TextOf(reply,"error")=="SAVED_AUTH_UNAVAILABLE"?7:8;
        }
        if(args.Length==1 && args[0]=="--login"){
            Process.Start(new ProcessStartInfo(Worker,"--login"){
                UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,WorkingDirectory=Root
            });
            StartBandWatch();
            return 0;
        }
        if(args.Length==1 && args[0]=="--self-test"){
            try{
                if(!PhoneKit.Test() || !BandKit.Test())return 4;
                if(!Night.EmbeddedFont || typeof(Desk).Assembly.GetManifestResourceInfo("Orbit.MiSansVF")==null)return 18;
                using(var model=typeof(Desk).Assembly.GetManifestResourceStream("Orbit.Model")){
                    if(model==null || model.Length<28 || model.Length>10*1024*1024 || new BinaryReader(model).ReadUInt32()!=0x46546c67)return 19;
                }
                if(!Ok(ToWorker("verifyPackage",new Map())) || !Ok(ToWorker("catalog",new Map()))
                    || Ok(ToWorker("openUrl",new Map())))return 1;
            }catch{return 2;}
            return 0;
        }
        bool probe=args.Length==1 && args[0]=="--render-test";
        bool bandPanel=args.Length==1 && args[0]=="--band-settings";
        bool quiet=args.Length==1 && args[0]=="--overview";
        if(args.Length!=0 && !probe && !bandPanel && !quiet)return 3;
        string output=null;
        if(probe){
            string folder=Environment.GetEnvironmentVariable("ORBIT_TEST_DIR");
            if(!String.IsNullOrEmpty(folder) && Directory.Exists(folder))
                output=Path.Combine(folder,"OrbitDesk-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".png");
        }
        bool first;
        // A private render probe never represents the installed UI. A running
        // production window must not cause a false success with zero images.
        using(var m=new Mutex(true,probe?null:@"Local\OrbitDeskV1",out first)){
            if(!first){
                if(probe)return 8;
                if(!quiet){
                    DesktopEntry.PermitExisting(Application.ExecutablePath);
                    PanelSignal.ShowDesktop();
                }
                return 0;
            }
            Application.EnableVisualStyles();
            using(var request=probe?null:PanelSignal.ListenDesktop())
            using(var restore=new System.Windows.Forms.Timer{Interval=120})
            using(var window=new Desk(probe,output,bandPanel,quiet)){
                if(!probe && window.desktopReady==null)StartBandWatch();
                if(request!=null){
                    restore.Tick+=(s,e)=>{if(request.WaitOne(0))DesktopEntry.Restore(window);};
                    restore.Start();
                }
                Application.Run(window);
                restore.Stop();
                if(probe)return window.resultCode;
            }
        }
        return 0;
    }
}
