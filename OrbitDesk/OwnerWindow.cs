using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Map=System.Collections.Generic.Dictionary<string,object>;

// The account page has no message bridge. The native form alone can ask the
// isolated process to verify a single band. Its replies never contain a grant.
sealed class OwnerWindow : Form {
    const string Origin="account.xiaomi.com";
    readonly string worker, selected;
    readonly bool review, observeOnly, alreadyConnected;
    readonly CheckBox launch=new Night.Choice(true);
    readonly Night.Steps steps;
    readonly Stopwatch choiceAge=new Stopwatch();
    readonly Label title=new Label(),sub=new Label(),state=new Label();
    readonly Button primary=new Night.Capsule(true), cancel=new Night.Capsule(), alternate=new Night.Capsule();
    readonly CheckBox allow=new Night.Choice(), confirm=new Night.Choice(), save=new Night.Choice(true);
    readonly Panel stage=new Night.Surface(), shell=new Panel();
    readonly ComboBox devices=new Night.Picker();
    readonly Timer clock=new Timer();
    readonly JavaScriptSerializer serializer=new JavaScriptSerializer{MaxJsonLength=16384,RecursionLimit=6};
    readonly Color accent=Night.Accent;
    readonly Stopwatch elapsed=new Stopwatch();
    readonly Stopwatch opening=new Stopwatch();
    Label loading;
    string openingStep;
    List<Choice> options;
    WebView2 web;
    ScanImage scanImage;
    Process proc;
    bool closed, terminal, committing, waiting, submitted;
    int timeout;
    internal Map Result {get;private set;}
    // Fixed, in-memory status only. No title or message is copied from a page.
    internal Action<string> Progress {get;set;}
    internal string Problem {get;private set;}
    void Status(string value){if(Progress!=null)Progress(value);}
    internal static string Phase(string code){
        switch(code){
        case "NETWORK": case "EXPIRED":return "D01";
        case "PAGE_REFUSED":return "D02";
        case "WEBVIEW":return "D03";
        case "PAGE_LOAD":return "D04";
        case "EXTRA_CHECK":return "D05";
        case "NOT_GRANTED": case "BAD_RESULT": case "REGION":return "D06";
        case "NO_MATCH": case "AMBIGUOUS": case "NO_NFC":return "D07";
        case "VERIFY_FAILED": case "BUSY": case "PROTECTED": case "UNREACHABLE":return "D08";
        case "SAVE_FAILED":return "D09";
        case "QR_REJECTED":return "D10";
        case "WEB_NAVIGATION":return "D11";
        case "POLL_REFUSED":return "D12";
        case "SERVICE_REFUSED":return "D13";
        case "INVENTORY_REFUSED":return "D14";
        default:return "D00";
        }
    }

    static string TextValue(Map value,string key){
        return value!=null && value.ContainsKey(key)?value[key] as string:null;
    }
    internal static Map ParseEvent(string text){
        if(String.IsNullOrEmpty(text) || text.Length>16384)throw new IOException();
        var reader=new JavaScriptSerializer{MaxJsonLength=16384,RecursionLimit=6};
        var data=reader.DeserializeObject(text) as Map;
        if(data==null || !data.ContainsKey("event"))throw new IOException();
        return data;
    }
    internal static string Matched(Map data){
        string suffix=TextValue(data,"suffix");
        return data!=null && data.Count==2 && TextValue(data,"event")=="matched" &&
            Regex.IsMatch(suffix??"",@"\A[0-9A-F]{4}\z")?suffix:null;
    }
    internal static bool LoginUrl(string value){
        if(String.IsNullOrEmpty(value) || value.Length>4096 ||
           Regex.IsMatch(value,@"[^\x21-\x7e]|\\"))
            return false;
        Uri uri;
        if(!Uri.TryCreate(value,UriKind.Absolute,out uri) || uri.Scheme!="https" || !uri.IsDefaultPort ||
           uri.UserInfo.Length!=0)return false;
        string host=uri.DnsSafeHost;
        if(host==Origin)return value.StartsWith("https://"+Origin+"/",StringComparison.Ordinal) &&
            !value.StartsWith("https://"+Origin+"//",StringComparison.Ordinal);
        if(host!="c3."+Origin && host!="ak."+Origin)return false;
        string initial="https://"+host+"/longPolling/login";
        return value==initial || value.StartsWith(initial+"?",StringComparison.Ordinal);
    }
    internal static bool PageFor(string first,string destination){
        if(!LoginUrl(first) || String.IsNullOrEmpty(destination) || destination.Length>16384 ||
            Regex.IsMatch(destination,@"[\x00-\x20\x7f]|\\") || !destination.StartsWith("https://",StringComparison.OrdinalIgnoreCase))return false;
        Uri u;
        if(!Uri.TryCreate(destination,UriKind.Absolute,out u) || !u.IsDefaultPort || u.UserInfo.Length!=0)return false;
        string host=u.DnsSafeHost;
        if(host!=Origin && host!=new Uri(first).DnsSafeHost)return false;
        string prefix="https://"+host+"/";
        if(!destination.StartsWith(prefix,StringComparison.OrdinalIgnoreCase))return false;
        // The login entry has a fixed route. A verified first-party origin can
        // subsequently serve additional confirmation pages on that same host.
        string path=destination.Substring(prefix.Length-1).Split('?','#')[0];
        return !path.StartsWith("//",StringComparison.Ordinal) &&
            !Regex.IsMatch(path,@"(?:^|/)(?:[.]|%2e){1,2}(?:/|$)|%5c|%2f",RegexOptions.IgnoreCase);
    }
    internal static Bitmap ReadPicture(Map msg){
        if(msg==null || msg.Count!=2 || TextValue(msg,"event")!="qr")return null;
        string text=TextValue(msg,"png");
        if(String.IsNullOrEmpty(text) || text.Length>15020)return null;
        byte[] data=null;
        try{
            data=Convert.FromBase64String(text);
            if(data.Length<24 || data.Length>11264 || data[0]!=137 || data[1]!=80 || data[2]!=78 ||
                data[3]!=71 || data[4]!=13 || data[5]!=10 || data[6]!=26 || data[7]!=10 ||
                data[16]!=0 || data[17]!=0 || data[20]!=0 || data[21]!=0)return null;
            int side=data[18]*256+data[19];
            if(side<96 || side>768 || data[22]*256+data[23]!=side)return null;
            using(var stream=new MemoryStream(data,false))
            using(var decoded=Image.FromStream(stream,false,true)){
                if(decoded.RawFormat.Guid!=System.Drawing.Imaging.ImageFormat.Png.Guid ||
                   decoded.Height!=side || decoded.Width!=side)return null;
                return new Bitmap(decoded);
            }
        }catch{return null;}
        finally{if(data!=null)Array.Clear(data,0,data.Length);}
    }
    sealed class ScanImage:Control {
        Bitmap image;
        internal ScanImage(Bitmap bitmap){
            SetStyle(ControlStyles.SupportsTransparentBackColor,true);
            image=bitmap;BackColor=Color.Transparent;Dock=DockStyle.Fill;TabStop=false;
            AccessibleName="小米账号一次性登录二维码";
            SizeChanged+=(s,e)=>Invalidate();
        }
        protected override void OnPaint(PaintEventArgs e){
            if(image==null)return;
            int room=Math.Min(Width,Height)-Math.Max(36,Night.Px(40));
            if(room<=0)return;
            int side=room<image.Width?room:(room/image.Width)*image.Width;
            var rect=new Rectangle((Width-side)/2,(Height-side)/2,side,side);
            int border=Night.Px(12);
            var quiet=Rectangle.Inflate(rect,border,border);
            e.Graphics.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            Night.Fill(e.Graphics,quiet,Night.Px(10),Color.White);
            e.Graphics.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
            e.Graphics.PixelOffsetMode=System.Drawing.Drawing2D.PixelOffsetMode.Half;
            e.Graphics.DrawImage(image,rect,0,0,image.Width,image.Height,GraphicsUnit.Pixel);
        }
        protected override void Dispose(bool disposing){
            if(disposing && image!=null){image.Dispose();image=null;}
            base.Dispose(disposing);
        }
    }
    void DisplayPicture(Map msg){
        var bitmap=ReadPicture(msg);
        if(bitmap==null){Fail("QR_REJECTED");return;}
        stage.Controls.Clear();
        steps.UpdateStep(2);
        scanImage=new ScanImage(bitmap);stage.Controls.Add(scanImage);
        title.Text="小米账号扫码登录";
        sub.Text="小米提供  ·  https://"+Origin+"  ·  仅本次有效";
        state.Text="请使用支持小米账号扫码的应用，在手机上核对并确认本次登录。不要分享二维码。";
        Status("扫码就绪");
    }
    internal sealed class Choice {
        internal string Id, Suffix;
        public override string ToString(){return "小米手环 9 NFC      ·      蓝牙尾号  "+Suffix;}
    }
    internal static List<Choice> Choices(object input){
        var rows=input as object[];
        if(rows==null || rows.Length<1 || rows.Length>50)return null;
        var values=new List<Choice>();
        var ids=new HashSet<string>();var tails=new HashSet<string>();
        foreach(var item in rows){
            var row=item as Map;
            string id=TextValue(row,"choice"),suffix=TextValue(row,"suffix");
            if(row==null || row.Count!=2 || !Regex.IsMatch(id??"",@"\A[0-9a-f]{32}\z") ||
                !Regex.IsMatch(suffix??"",@"\A[0-9A-F]{4}\z") || !ids.Add(id) || !tails.Add(suffix))return null;
            values.Add(new Choice{Id=id,Suffix=suffix});
        }
        return values;
    }
    internal static Map ResultFor(Map data,string target,bool remember,bool join=false){
        bool storageError=join && remember && data!=null && data.ContainsKey("save_error") && true.Equals(data["save_error"]);
        if(data==null || data.Count!=(join?7:6)+(storageError?1:0) || TextValue(data,"event")!="verified" ||
           !data.ContainsKey("verified") || !true.Equals(data["verified"]) ||
           !data.ContainsKey("saved") || !(remember&&!storageError).Equals(data["saved"]) ||
           !data.ContainsKey("installed") || !(data["installed"] is bool) || !data.ContainsKey("version"))return null;
        string id=TextValue(data,"target");
        if(!Regex.IsMatch(id??"",@"\A[0-9a-f]{16}\z") || (target!="" && id!=target))return null;
        var version=data["version"];
        if(version!=null && (!(version is int) || (int)version<1 || (int)version>=1000))return null;
        var result=new Map{{"ok",true},{"authenticated",true},{"installed",data["installed"]},{"installed_version",version}};
        if(join){
            if(!data.ContainsKey("started") || !data["installed"].Equals(data["started"]))return null;
            if(true.Equals(data["started"])){
                result["link"]=new Map{{"running",true},{"route","direct"},{"state","LINKED"}};
            }else if(storageError || version!=null)return null;
        }
        if(storageError)result["save_error"]=true;
        else if(remember)result["saved_target"]=id;
        return result;
    }
    static string Explain(string code){
        switch(code){
        case "PAGE_REFUSED":return "登录页面或跳转地址无法确认。已停止本次登录，未修改手环。";
        case "QR_REJECTED":return "未取得与本次登录对应的小米二维码。可以关闭后改用电脑网页登录。";
        case "WEB_NAVIGATION":return "小米网页跳转到了无法确认的地址。请关闭后使用「显示小米二维码」。";
        case "POLL_REFUSED":return "小米的等待确认地址与本轮登录不匹配，或该地址发生了跳转。";
        case "SERVICE_REFUSED":return "收到登录确认，但服务回调地址无法核实。未向该地址提交数据。";
        case "INVENTORY_REFUSED":return "小米的设备列表请求发生意外跳转。星眸没有跟随跳转或保存设备授权。";
        case "PAGE_LOAD":return "独立窗口已启动，但小米登录页没有加载成功。请检查网络连接和系统时间后再试。";
        case "WEBVIEW":return "独立登录窗口未能正常启动或已意外关闭。请关闭后再试。若反复出现，请检查 Microsoft Edge WebView2 运行时。";
        case "EXTRA_CHECK":return "小米要求额外安全验证。请在小米官方渠道完成后再试。星眸不收集验证码。";
        case "NOT_GRANTED":return "账号服务没有提供可用于这只手环的完整授权。请保留原绑定，不要重置。";
        case "BAD_RESULT":return "小米返回的设备列表不完整或格式已变化。此次没有尝试连接。";
        case "NO_NFC":return "未找到可明确识别的小米手环 9 NFC。请核对中国大陆区的原绑定账号。";
        case "NO_MATCH":return "列表中没有与本机所选手环一致的设备。请核对目标，不要切换新手机。";
        case "REGION":return "目前仅支持中国大陆区的小米运动健康账号。";
        case "BUSY":return "手环正被其他连接使用。请保留现有连接，等原连接安全结束后再验证。";
        case "PROTECTED":return "本机已有授权或待核验记录，请使用原记录验证。此次没有覆盖。";
        case "AMBIGUOUS":return "账号中存在重复设备或相同尾号，无法唯一确认。已取消连接。";
        case "EXPIRED":return "本次登录或设备选择已超时。关闭后可以重新开始。";
        case "SAVE_FAILED":return "手环已通过验证，但本机未能确认保存结果。请先查看已有记录。";
        case "UNREACHABLE":return "未能与手环通信。请确认已开启蓝牙且手环在附近。请勿解绑或重置。";
        case "VERIFY_FAILED":return "手环未能完成验证。未保存授权，原有连接与数据不变。";
        case "NETWORK":return "小米账号服务暂时不可用，或登录未完成。请检查网络与账号地区。";
        case "CANCELLED":return "已取消，未发起新的验证。";
        default:return "未能完成本次操作。请保留原绑定，关闭窗口后查看设备状态。";
        }
    }
    // The stage replaces all its controls after login. Apply the same
    // system-DPI conversion to both the initial and later controls.
    readonly float pixels;
    int Px(int value){return (int)Math.Round(value*pixels,MidpointRounding.AwayFromZero);}
    void BoundsFor(Control c,int x,int y,int w,int h){
        c.SetBounds(Px(x),Px(y),Px(x+w)-Px(x),Px(y+h)-Px(y));
    }
    Label Copy(string text,int y,int height){
        var c=new Label{Text=text,
            ForeColor=Night.Muted,BackColor=Color.Transparent,
            TextAlign=ContentAlignment.MiddleLeft,UseMnemonic=false,Anchor=AnchorStyles.Top|AnchorStyles.Left|AnchorStyles.Right};
        BoundsFor(c,24,y,532,height);
        return c;
    }
    void Position(Control c,int x,int y,int w,int h,string caption){
        BoundsFor(c,x,y,w,h);c.Text=caption;shell.Controls.Add(c);
    }
    internal OwnerWindow(string executable,string target,bool viewOnly,bool passive=false,bool inUse=false){
        observeOnly=passive;alreadyConnected=inUse;
        worker=executable;selected=target;review=viewOnly;
        AutoScaleMode=AutoScaleMode.None;
        using(var screen=Graphics.FromHwnd(IntPtr.Zero))pixels=screen.DpiX/96f;
        Text=review?"星眸桌搭  ·  核对已连接手环":"星眸桌搭  ·  导入已绑定手环";
        Font=Night.Type();Night.Apply(this);
        FormBorderStyle=FormBorderStyle.FixedDialog;StartPosition=FormStartPosition.CenterParent;
        ShowInTaskbar=false;MinimizeBox=false;MaximizeBox=false;AutoScroll=true;
        ClientSize=new Size(Px(632),Px(648));
        BoundsFor(shell,0,0,632,648);shell.BackColor=Night.Background;Controls.Add(shell);
        title.Font=Night.Type(16,true);title.TextAlign=ContentAlignment.MiddleLeft;
        Position(title,26,14,580,39,"从小米运动健康导入");
        sub.ForeColor=Night.Muted;sub.TextAlign=ContentAlignment.MiddleLeft;
        Position(sub,28,53,578,27,"小米手环 9 NFC  ·  中国大陆区  ·  已绑定的设备");
        steps=new Night.Steps("同意查询","登录账号",viewOnly?"核对手环":"连接手环");
        steps.Font=Night.Type(9.75f);
        Position(steps,28,84,576,34,"");
        Position(stage,26,136,580,362,"");
        state.ForeColor=Night.Muted;state.UseMnemonic=false;state.TextAlign=ContentAlignment.MiddleLeft;
        state.Font=Night.Type(9.5f);
        Position(state,28,502,576,65,"保留原有绑定，无需重置手环或选择「连接新手机」。");
        Position(cancel,288,579,110,44,"取消");cancel.Click+=(s,e)=>{
            if(committing)return;
            if(Result!=null)DialogResult=DialogResult.OK;
            Close();
        };
        Position(alternate,26,579,190,44,"电脑网页登录");
        alternate.ForeColor=Night.Accent;alternate.Enabled=false;
        alternate.Click+=async(s,e)=>{if(!submitted)await Proceed(false);};
        Position(primary,412,579,194,44,"显示小米二维码");
        primary.Enabled=false;primary.Click+=async(s,e)=>await Proceed(true);
        var heading=Copy(review?"仅核对当前手环":"连接你已有的手环",14,38);
        heading.Font=Night.Type(13,true);heading.ForeColor=Night.Ink;
        stage.Controls.Add(heading);
        stage.Controls.Add(Copy("选择扫码或网页登录。请勿分享登录链接、二维码或验证码。",56,63));
        stage.Controls.Add(Copy("本次会话可能有较广权限。星眸只查询已绑定设备，不读取运动或健康记录。设备列表可能包含授权，仅在内存中处理，不保留账号登录状态。",123,78));
        stage.Controls.Add(Copy(review?
            "匹配后立即释放会话和设备授权。本次不会发起蓝牙验证或保存授权。":
            "按蓝牙尾号选手环。默认启动已有桌宠，可改为仅验证。安装仍需确认。",205,66));
        BoundsFor(allow,23,278,534,64);allow.Text="同意本次登录并查询自己已绑定的设备";allow.ForeColor=Night.Ink;
        allow.CheckedChanged+=(s,e)=>{if(!submitted)primary.Enabled=alternate.Enabled=allow.Checked;};stage.Controls.Add(allow);
        if(review){
            title.Text="核对已连接的手环";
            state.Text="Windows 显示手环已连接。本次不连接手环、不保存授权，也不会断开原有连接。";
            allow.Text="同意查询自己的已绑定设备，仅核对当前手环";
        }
        if(alreadyConnected && !review)
            state.Text="可先扫码。请在确认连接前正常结束原管理端连接。无需解绑或重置。";
        clock.Interval=500;
        clock.Tick+=(s,e)=>{
            if(closed || terminal)return;
            if(PageOverdue(openingStep,opening.ElapsedMilliseconds)){Fail(openingStep);return;}
            if(timeout>0 && elapsed.Elapsed.TotalSeconds>timeout)Fail(committing?"INTERRUPTED":"EXPIRED");
        };
        FormClosing+=(s,e)=>{if(committing && !terminal && e.CloseReason==CloseReason.UserClosing)e.Cancel=true;};
        FormClosed+=(s,e)=>{closed=true;StopAll();clock.Dispose();};
        Shown+=(s,e)=>{
            var area=Screen.FromControl(this).WorkingArea;
            if(Height>area.Height-20 || Width>area.Width-20){
                Height=Math.Min(Height,area.Height-20);Width=Math.Min(Width,area.Width-20);
                Top=Math.Max(area.Top+8,Math.Min(Top,area.Bottom-Height-8));
                Left=Math.Max(area.Left+8,Math.Min(Left,area.Right-Width-8));
            }
        };
    }
    void ResetDeadline(int seconds){timeout=seconds;elapsed.Restart();clock.Start();}
    internal static bool PageOverdue(string step,long ms){
        return (step=="WEBVIEW" && ms>=15000) || (step=="PAGE_LOAD" && ms>=25000);
    }
    void EndOpening(){
        openingStep=null;opening.Reset();
        if(loading!=null){loading.Dispose();loading=null;}
    }
    void DropPage(){
        EndOpening();
        if(scanImage!=null){scanImage.Dispose();scanImage=null;}
        if(web!=null){
            var old=web;web=null;
            try{stage.Controls.Remove(old);old.Dispose();}catch{}
        }
    }
    void StopAll(){
        clock.Stop();DropPage();
        if(proc!=null){
            var own=proc;proc=null;
            try{own.StandardInput.Close();}catch{}
            try{if(!own.HasExited && !own.WaitForExit(320))own.Kill();}catch{}
            own.Dispose();
        }
        options=null;
        if(!devices.IsDisposed)devices.Items.Clear();
    }
    void Fail(string code){
        if(closed || terminal || IsDisposed)return;
        terminal=true;committing=false;StopAll();
        stage.Controls.Clear();
        primary.Visible=alternate.Visible=false;cancel.Text="关闭";cancel.Enabled=true;
        BoundsFor(cancel,412,579,194,44);
        title.Text=review?"未完成核对":"未完成导入";
        Problem=Phase(code);
        steps.UpdateStep(waiting || options!=null || choiceAge.IsRunning?3:2,true);
        Status(Problem);
        sub.Text="本次操作已结束  ·  "+Problem+"  ·  排查时只需提供错误编号";
        var message=Copy(Explain(code),35,125);
        message.ForeColor=Night.Warn;message.Font=Night.Type(12,true);
        stage.Controls.Add(message);
        stage.Controls.Add(Copy("仍可使用已保存的本机授权，或由机主提供已有单台设备授权。请不要把密码、验证码和设备授权发给其他人。",174,99));
        state.Text=review?"原有连接保持不变。关闭窗口后可查看错误编号。":"如已出现配对提示，请先核对设备身份。此窗口不会自动重试。";
        cancel.Focus();
    }
    void LoginState(bool useQr){
        submitted=true;allow.Enabled=false;primary.Visible=alternate.Visible=false;
        BoundsFor(cancel,412,579,194,44);
        steps.UpdateStep(2);stage.Controls.Clear();title.Text="登录小米账号";
        var heading=Copy(useQr?"正在请求登录二维码":"正在准备登录页",98,55);
        heading.ForeColor=Night.Accent;heading.Font=Night.Type(14,true);stage.Controls.Add(heading);
        stage.Controls.Add(Copy("请稍候。关闭后将取消本次登录请求。",159,68));
        state.Text=useQr?"正在向小米请求本次登录二维码…":"正在向小米请求本次登录页面…";
        Status(useQr?"请求扫码":"请求网页");
    }
    void BeginWeb(string address){
        steps.UpdateStep(2);stage.Controls.Clear();title.Text="登录小米账号";Status("准备窗口");
        openingStep="WEBVIEW";opening.Restart();
        loading=new Label{Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,
            ForeColor=accent,Text="正在创建独立登录窗口…",UseMnemonic=false};
        stage.Controls.Add(loading);
        sub.Text="小米网页  ·  https://"+new Uri(address).DnsSafeHost+"  ·  本次私密窗口";
        state.Text="如果 15 秒内没有启动，星眸会停止本次请求并显示错误编号。";
    }
    void PageReady(){
        Status("网页就绪");
        state.Text="请在上方小米网页完成登录确认。请不要分享密码、验证码、二维码或登录链接。";
    }
    void Connecting(bool join){
        committing=true;waiting=false;cancel.Enabled=false;confirm.Enabled=false;save.Enabled=false;devices.Enabled=false;
        launch.Enabled=false;
        state.ForeColor=Night.Accent;steps.UpdateStep(3);
        title.Text="请看手环，确认连接";
        sub.Text=join?"正在连接蓝牙，随后会检查并启动已安装的桌宠。":"正在验证蓝牙连接，保留原有绑定。";
        state.Text="如果手环弹出连接请求，请在手环上点同意。没有提示时，等待连接即可。";
        Status(join?"连接并启动":"验证连接");
        ResetDeadline(118);
    }
    void Occupied(int left){
        ResetDeadline(left);committing=false;waiting=true;
        title.Text="选择要连接的手环";
        sub.Text="登录页面已关闭  ·  本次账号下的小米手环 9 NFC";
        steps.UpdateStep(3,true);state.ForeColor=Night.Warn;
        cancel.Enabled=confirm.Enabled=save.Enabled=launch.Enabled=devices.Enabled=true;
        confirm.Checked=false;primary.Enabled=false;
        state.Text="手环仍在其他程序中连接。请先正常断开，再勾选确认。剩余 "+left+" 秒内无需重新扫码。";
        Status("等待释放");
    }
    async Task DisplayPage(string address){
        if(!LoginUrl(address) || web!=null){Fail("PAGE_REFUSED");return;}
        var root=OrbitFolders.User("AccountWeb");
        foreach(var p in new[]{Path.GetDirectoryName(root),root}){
            if(Directory.Exists(p) && (File.GetAttributes(p)&FileAttributes.ReparsePoint)!=0)throw new IOException();
        }
        Directory.CreateDirectory(root);
        BeginWeb(address);
        var page=new WebView2{Dock=DockStyle.Fill,Visible=false,DefaultBackgroundColor=Night.Card,AllowExternalDrop=false,
            CreationProperties=new CoreWebView2CreationProperties{
                UserDataFolder=root,ProfileName="Owner",IsInPrivateModeEnabled=true}};
        web=page;stage.Controls.Add(page);
        await page.EnsureCoreWebView2Async();
        if(closed || terminal || page!=web || page.IsDisposed)return;
        var core=page.CoreWebView2;
        if(!core.Profile.IsInPrivateModeEnabled){Fail("PAGE_REFUSED");return;}
        openingStep="PAGE_LOAD";opening.Restart();Status("加载网页");
        loading.Text="正在连接小米账号服务…";
        state.Text="正在加载小米登录页。若 25 秒内没有响应，本次请求将自动停止。";
        var settings=core.Settings;
        settings.AreHostObjectsAllowed=false;settings.IsWebMessageEnabled=false;
        settings.IsGeneralAutofillEnabled=false;settings.IsPasswordAutosaveEnabled=false;
        settings.AreDevToolsEnabled=false;settings.AreDefaultContextMenusEnabled=false;
        settings.IsStatusBarEnabled=false;settings.AreBrowserAcceleratorKeysEnabled=false;
        core.NewWindowRequested+=(s,e)=>e.Handled=true;
        core.LaunchingExternalUriScheme+=(s,e)=>e.Cancel=true;
        core.DownloadStarting+=(s,e)=>{e.Cancel=true;e.Handled=true;};
        core.PermissionRequested+=(s,e)=>{e.State=CoreWebView2PermissionState.Deny;e.SavesInProfile=false;};
        bool firstPageLoaded=false;
        core.NavigationStarting+=(s,e)=>{
            if(closed || terminal || IsDisposed || page!=web){e.Cancel=true;return;}
            if(!PageFor(address,e.Uri)){
                e.Cancel=true;
                if(firstPageLoaded){
                    // An external landing page is not the account result. Do
                    // not leave the approved origin, or abandon an independent
                    // pending vendor response just because a link was blocked.
                    state.Text="未打开外部地址。仍在等待小米返回本次登录结果。";
                    Status("等待确认");
                }else{
                    BeginInvoke((Action)(()=>{if(page==web)Fail("WEB_NAVIGATION");}));
                }
            }else{
                sub.Text="小米网页  ·  https://"+new Uri(e.Uri).DnsSafeHost+"  ·  本次私密窗口";
            }
        };
        ulong step=0;
        core.NavigationStarting+=(s,e)=>{if(!e.Cancel)step=e.NavigationId;};
        core.ProcessFailed+=(s,e)=>{
            if(e.ProcessFailedKind!=CoreWebView2ProcessFailedKind.BrowserProcessExited &&
                e.ProcessFailedKind!=CoreWebView2ProcessFailedKind.RenderProcessExited)return;
            if(!closed && !IsDisposed && page==web)
                BeginInvoke((Action)(()=>{if(page==web)Fail("WEBVIEW");}));
        };
        // Reveal a live document before optional resources finish. No page
        // inspection, scripting, form access, screenshots or account storage.
        core.DOMContentLoaded+=(s,e)=>{
            if(closed || terminal || IsDisposed || page!=web || step!=e.NavigationId || loading==null)return;
            EndOpening();page.Visible=true;
            state.Text="小米网页正在完成加载。请只在上方网页中操作，不要分享登录信息。";
        };
        core.NavigationCompleted+=(s,e)=>{
            if(closed || terminal || IsDisposed || page!=web || step!=e.NavigationId)return;
            if(e.IsSuccess && e.HttpStatusCode>=200 && e.HttpStatusCode<400){
                firstPageLoaded=true;
                EndOpening();page.Visible=true;
                PageReady();
            }else if(e.WebErrorStatus!=CoreWebView2WebErrorStatus.OperationCanceled){
                ulong failed=e.NavigationId;
                BeginInvoke((Action)(()=>{if(page==web && step==failed)Fail("PAGE_LOAD");}));
            }
        };
        core.ServerCertificateErrorDetected+=(s,e)=>e.Action=CoreWebView2ServerCertificateErrorAction.Cancel;
        // The webview is for the vendor's UI only. No script or cookie access.
        core.Navigate(address);
    }
    void ShowReview(string suffix){
            if(!review || selected=="" || suffix==null){Fail("BAD_RESULT");return;}
            terminal=true;StopAll();
            stage.Controls.Clear();
            steps.UpdateStep(3);title.Text="账号中的手环已匹配";Status("已核对");
            sub.Text="小米手环 9 NFC  ·  蓝牙尾号 "+suffix;
            stage.Controls.Add(Copy("这只手环与 Windows 当前连接记录一致。账号返回了设备授权信息，尚未验证蓝牙连接。",36,99));
            stage.Controls.Add(Copy("这次仅核对。若要改由星眸管理，请先正常结束原管理端连接，再从账号导入并验证。不需要重置手环或更换手机。",150,114));
            primary.Visible=false;cancel.Text="完成";BoundsFor(cancel,412,579,194,44);
            state.Text="临时账号会话和本次查询结果已释放。没有写入手环或保存授权。";
            Result=new Map{{"ok",true},{"account_match",true}};
            cancel.DialogResult=DialogResult.OK;
    }
    internal void ShowSelection(List<Choice> list){
        if(review){Fail("BAD_RESULT");return;}
        DropPage();stage.Controls.Clear();options=list;BoundsFor(cancel,288,579,110,44);
        steps.UpdateStep(3);
        waiting=true;title.Text="选择要连接的手环";Status("等待选择");
        sub.Text="登录页面已关闭  ·  本次账号下的小米手环 9 NFC";
        var line=Copy("核对蓝牙尾号",12,38);line.ForeColor=Night.Ink;line.Font=Night.Type(11.5f,true);
        stage.Controls.Add(line);
        devices.DropDownStyle=ComboBoxStyle.DropDownList;devices.FlatStyle=FlatStyle.Flat;
        devices.BackColor=Night.Field;devices.ForeColor=Night.Ink;devices.Font=Night.Type(11.5f);
        BoundsFor(devices,24,53,532,40);
        devices.AccessibleName="本次账号下的手环尾号";
        foreach(var option in list)devices.Items.Add(option);
        stage.Controls.Add(devices);
        var note=Copy(alreadyConnected?"请正常结束另一个管理端的连接，保留配对。":"连接时请看手环，若有确认提示请点同意。",94,40);
        stage.Controls.Add(note);
        BoundsFor(launch,24,140,532,46);launch.Checked=true;
        launch.Text=observeOnly?"自动启动桌宠并联动，隐藏后等手环返回":"自动启动桌宠并联动，意外隐藏 15 秒后尝试重开";
        BoundsFor(save,24,192,532,52);save.Text="加密保存授权，仅当前 Windows 用户可用";
        BoundsFor(confirm,24,253,532,91);confirm.ForeColor=Night.Ink;
        stage.Controls.Add(launch);stage.Controls.Add(save);stage.Controls.Add(confirm);
        devices.SelectedIndex=-1;
        EventHandler changed=(s,e)=>{
            confirm.Checked=false;primary.Enabled=false;
            primary.Text=launch.Checked?"连接并启动桌宠":"仅验证手环";
            confirm.Text=launch.Checked?"我已核对手环，允许蓝牙直连、系统配对、检查应用列表并启动已安装的桌宠":
                "我已核对手环，允许本次蓝牙连接、系统配对与应用列表检查";
        };
        devices.SelectedIndexChanged+=changed;save.CheckedChanged+=changed;launch.CheckedChanged+=changed;
        confirm.CheckedChanged+=(s,e)=>{
            primary.Enabled=!terminal && waiting && devices.SelectedIndex>=0 && confirm.Checked && !committing;
        };
        changed(null,null);primary.Visible=true;
        state.Text="请在两分钟内确认。取消勾选自动启动，即可只验证连接。";
        choiceAge.Restart();ResetDeadline(120);devices.Focus();
    }
    void PresentResult(Map response){
        bool joined=response.ContainsKey("link");
        bool stored=response.ContainsKey("saved_target");
        bool failed=response.ContainsKey("save_error");
        stage.Controls.Clear();steps.UpdateStep(3,failed);
        title.Text=joined?"手环已连接":"手环验证通过";
        sub.Text="小米手环 9 NFC  ·  蓝牙直连";
        var first=Copy(joined?"已请求打开星眸桌宠":true.Equals(response["installed"])?"已确认安装星眸桌宠":"手环上还没有星眸桌宠",42,58);
        first.ForeColor=Night.Accent;first.Font=Night.Type(14,true);stage.Controls.Add(first);
        stage.Controls.Add(Copy(joined?"正在等手环回执。收到后总览会显示「已联动」，无需再次点击验证。":
            true.Equals(response["installed"])?"本次仅验证连接。需要启动时，请在设备页点「验证并联动」。":
            "到设备连接页可以单独确认安装，本次没有写入应用。",113,94));
        stage.Controls.Add(Copy(failed?"无法保存授权，下次请重新导入。":stored?"授权已为当前 Windows 用户加密保存。":"本次未保存设备授权。",220,57));
        state.ForeColor=Night.Muted;
        state.Text="账号登录已结束。正在返回设备页。";
        primary.Visible=alternate.Visible=false;cancel.Text="完成";cancel.Enabled=true;
        BoundsFor(cancel,412,579,194,44);cancel.BackColor=Night.Blue;cancel.ForeColor=Night.Selected;
    }
    async Task<Map> Receive(){
        if(proc==null)throw new InvalidOperationException();
        var text=await proc.StandardOutput.ReadLineAsync();
        if(closed || terminal || String.IsNullOrEmpty(text) || text.Length>16384)throw new IOException();
        var data=ParseEvent(text);
        if(TextValue(data,"event")=="failed"){Fail(TextValue(data,"error"));return null;}
        return data;
    }
    async Task Proceed(bool useQr){
        if(terminal || closed || !ContainsFocus || ActiveForm!=this || committing || !primary.Enabled)return;
        primary.Enabled=false;
        try{
            if(!submitted){
                if(!allow.Checked || !File.Exists(worker) || (selected!="" &&
                   !Regex.IsMatch(selected,@"\A[a-f0-9]{16}\z"))){Fail("CANCELLED");return;}
                LoginState(useQr);
                var start=new ProcessStartInfo(worker,"--owner-window"){
                    UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden,
                    WorkingDirectory=Path.GetDirectoryName(worker),RedirectStandardInput=true,
                    RedirectStandardOutput=true,RedirectStandardError=true,
                    StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
                start.EnvironmentVariables.Remove("SSLKEYLOGFILE");
                proc=Process.Start(start);
                proc.ErrorDataReceived+=(s,e)=>{};proc.BeginErrorReadLine();
                ResetDeadline(205);
                var request=new Map{{"command",review?"review":"begin"},{"consent",true},{"target",selected}};
                if(useQr)request["presentation"]="qr";
                await proc.StandardInput.WriteLineAsync(serializer.Serialize(request));
                var first=await Receive();
                if(first==null || terminal || closed)return;
                if(useQr){
                    try{DisplayPicture(first);}finally{first.Clear();}
                }else{
                    if(first.Count!=2 || TextValue(first,"event")!="page"){Fail("PAGE_REFUSED");return;}
                    try{await DisplayPage(TextValue(first,"url"));}
                    catch{Fail("WEBVIEW");return;}
                }
                if(terminal || closed)return;
                var next=await Receive();
                if(next==null || terminal || closed)return;
                if(review){ShowReview(Matched(next));return;}
                var list=next.Count==2 && TextValue(next,"event")=="choices" && next.ContainsKey("items")
                    ? Choices(next["items"]):null;
                if(list==null){Fail("BAD_RESULT");return;}
                ShowSelection(list);
                return;
            }
            if(review || !waiting || devices.SelectedIndex<0 || !confirm.Checked || options==null ||
               devices.SelectedIndex>=options.Count || choiceAge.Elapsed.TotalSeconds>120){Fail("EXPIRED");return;}
            var item=options[devices.SelectedIndex];
            if(!ReferenceEquals(item,devices.SelectedItem)){Fail("CANCELLED");return;}
            bool remember=save.Checked;
            var join=launch.Checked;
            Connecting(join);
            var confirmChoice=new Map{{"command",join?"connect":"verify"},{"choice",item.Id},
                {"suffix",item.Suffix},{"owner",true},{"remember",remember}};
            if(join && observeOnly)confirmChoice["observe_only"]=true;
            await proc.StandardInput.WriteLineAsync(serializer.Serialize(confirmChoice));
            var message=await Receive();
            if(message==null || terminal || closed)return;
            if(join && message.Count==1 && TextValue(message,"event")=="occupied"){
                int left=120-(int)Math.Ceiling(choiceAge.Elapsed.TotalSeconds);
                if(left<1){Fail("EXPIRED");return;}
                Occupied(left);return;
            }
            var result=ResultFor(message,selected,remember,join);
            if(result==null){Fail("BAD_RESULT");return;}
            terminal=true;committing=false;Result=result;StopAll();
            PresentResult(result);
            await Task.Delay(result.ContainsKey("save_error")?4200:1900);
            if(closed || IsDisposed)return;
            DialogResult=DialogResult.OK;
            Close();
        }catch{Fail("UNAVAILABLE");}
    }
}
