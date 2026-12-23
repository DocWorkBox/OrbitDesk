// Acceptance images of native controls. This STA has a temporary, empty
// profile. It never shows a window, initializes a browser or connects to a device.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Map=System.Collections.Generic.Dictionary<string,object>;

internal static class AcceptanceWindows {
    const BindingFlags Flags=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
    const string Target="0123456789abcdef";
    static string directory,currentName;
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    static T Field<T>(object instance,string name){
        return (T)instance.GetType().GetField(name,Flags).GetValue(instance);
    }
    static object Invoke(object instance,string action,params object[] args){
        var method=instance.GetType().GetMethod(action,Flags);
        if(method==null)throw new InvalidOperationException(action);
        return method.Invoke(instance,args);
    }
    static void Save(Control root,string name){
        root.CreateControl();root.PerformLayout();
        foreach(Control c in root.Controls){c.CreateControl();c.PerformLayout();}
        if(root.Width<100 || root.Height<80 || root.Width>5000 || root.Height>4000)
            throw new InvalidOperationException("Unexpected geometry: "+name);
        using(var image=new Bitmap(root.Width,root.Height,PixelFormat.Format32bppRgb)){
            root.DrawToBitmap(image,root.ClientRectangle);
            image.Save(Path.Combine(directory,name+".png"),ImageFormat.Png);
            Console.WriteLine("{0} {1}x{2}",name,root.Width,root.Height);
        }
    }
    static void SaveClient(Form form,string name){
        // Keep inherited fonts and colors when moving the client to a detached
        // control. Form.DrawToBitmap also paints invisible window chrome.
        form.CreateControl();form.PerformAutoScale();form.PerformLayout();
        using(var client=new Panel{Size=form.ClientSize,BackColor=form.BackColor,
                ForeColor=form.ForeColor,Font=form.Font,Padding=form.Padding}){
            client.SuspendLayout();
            foreach(Control c in form.Controls.Cast<Control>().ToArray())client.Controls.Add(c);
            client.ResumeLayout(true);
            Save(client,name);
        }
    }
    internal static DialogResult CaptureOnly(Form form){
        if(String.IsNullOrEmpty(currentName))throw new InvalidOperationException();
        if(currentName=="band-updateLiveBand"){
            var buttons=form.Controls.OfType<Button>().ToArray();
            var choices=form.Controls.OfType<Night.Surface>().Single().Controls.OfType<CheckBox>();
            var positive=buttons.Single(b=>b.DialogResult==DialogResult.OK);
            if(choices.Any() || form.Controls.OfType<CheckBox>().Any() || buttons.Length!=2 ||
                positive.Text!="升级并联动" || !positive.Enabled || form.AcceptButton!=null ||
                form.CancelButton==null || form.ActiveControl!=(Control)form.CancelButton)
                throw new InvalidOperationException("The running device must have one explicit upgrade decision, default Cancel");
            var labels=form.Controls.OfType<Night.Surface>().Single().Controls.OfType<Label>().ToArray();
            if(!labels.Any(l=>l.Text.Contains("无法降级")) || !labels.Any(l=>l.Text.Contains("动作灵敏度") && l.Text.Contains("V1.0.2")) ||
               !labels.Any(l=>l.Text.Contains(Target.Substring(10).ToUpperInvariant())))
                throw new InvalidOperationException("Missing update notice");
            foreach(var l in labels)
                if(l.Height+1<Night.Length(l.Text,l.Font,l.Width)-4)throw new InvalidOperationException("Clipped update text");
        }
        if(currentName=="band-checkBand"){
            var group=form.Controls.OfType<Night.Surface>().Single();
            var choices=group.Controls.OfType<CheckBox>().ToArray();
            var consent=form.Controls.OfType<CheckBox>().Single();
            var ok=form.Controls.OfType<Button>().Single(x=>x.DialogResult==DialogResult.OK);
            var manual=group.Controls.OfType<Night.Surface>().Single().Controls.OfType<TextBox>().Single();
            if(!choices[0].Checked || !choices[2].Checked || manual.Enabled || ok.Enabled || consent.Checked)throw new InvalidOperationException("Default");
            consent.Checked=true;
            if(!ok.Enabled || ok.Text!="连接并联动")throw new InvalidOperationException("Saved one-step");
            choices[2].Checked=false;
            if(consent.Checked || ok.Enabled || ok.Text!="仅验证手环")throw new InvalidOperationException("Review");
            choices[2].Checked=true;choices[0].Checked=false;
            if(!manual.Enabled || ok.Enabled)throw new InvalidOperationException("Manual");
            manual.Text=new string('a',32);
            if(ok.Enabled)throw new InvalidOperationException("Reconfirm");
            consent.Checked=true;
            if(!ok.Enabled)throw new InvalidOperationException("Grant");
            choices[1].Checked=true;
            if(consent.Checked || ok.Enabled)throw new InvalidOperationException("Reconfirm save");
            choices[0].Checked=true;
            if(manual.Enabled || manual.Text!="" || choices[1].Checked || ok.Enabled)throw new InvalidOperationException("Clear");
        }
        if(currentName=="band-review" || currentName=="band-change"){
            var choices=form.Controls.OfType<Night.Surface>().Single().Controls.OfType<CheckBox>().ToArray();
            choices[currentName=="band-review"?2:0].Checked=false;
        }
        SaveClient(form,currentName);
        return DialogResult.Cancel;
    }
    static void HideSite(Panel area,string source){
        // No login page is ever loaded. This is deliberately unrelated to
        // the layout or appearance of a vendor's actual web page.
        area.Controls.Clear();
        var cover=new Label{Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,
            Text=source+" 官方网页区域\r\n\r\n验收遮罩  ·  未加载账号内容",Font=Night.Type(11),ForeColor=Night.Muted};
        area.Controls.Add(cover);
    }
    static Map BlankCode(){
        using(var bmp=new Bitmap(400,400,PixelFormat.Format24bppRgb))
        using(var g=Graphics.FromImage(bmp))
        using(var stream=new MemoryStream()){
            g.Clear(Color.White);
            using(var font=new Font("Microsoft YaHei UI",22,FontStyle.Bold,GraphicsUnit.Pixel))
                TextRenderer.DrawText(g,"验收遮罩\r\n未生成登录码",font,new Rectangle(0,0,400,400),
                    Color.FromArgb(63,66,72),TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);
            bmp.Save(stream,ImageFormat.Png);
            return new Map{{"event","qr"},{"png",Convert.ToBase64String(stream.ToArray())}};
        }
    }
    static void Account(string name){
        bool review=name.StartsWith("review");
        using(var form=new OwnerWindow("",review?Target:"",review,false,name=="occupied")){
            try{
                var allow=Field<CheckBox>(form,"allow");
                allow.Checked=name!="intro" && name!="review";
                if(name!="intro" && name!="review" && name!="accept"){
                    Invoke(form,"LoginState",name!="web" && name!="loading");
                    Field<Button>(form,"primary").Enabled=false;
                    if(name=="scan")Invoke(form,"DisplayPicture",BlankCode());
                    else if(name=="web" || name=="loading"){
                        Invoke(form,"BeginWeb","https://account.xiaomi.com/");
                        if(name=="web"){
                            Invoke(form,"EndOpening");Invoke(form,"PageReady");
                            HideSite(Field<Panel>(form,"stage"),"小米账号");
                        }
                    }else if(name=="review-result")Invoke(form,"ShowReview","01AF");
                    else if(name=="error")Invoke(form,"Fail","WEB_NAVIGATION");
                    else if(name!="request"){
                        form.ShowSelection(OwnerWindow.Choices(new object[]{
                            new Map{{"choice",new string('1',32)},{"suffix","01AF"}},
                            new Map{{"choice",new string('2',32)},{"suffix","52BE"}}}));
                        if(name!="list"){
                            Field<ComboBox>(form,"devices").SelectedIndex=0;
                            bool open=name!="verify" && name!="verified";
                            Field<CheckBox>(form,"launch").Checked=open;
                            Field<CheckBox>(form,"save").Checked=true;
                            Field<CheckBox>(form,"confirm").Checked=true;
                            if(name!="selected" && name!="verify"){
                                Field<Button>(form,"primary").Enabled=false;
                                Invoke(form,"Connecting",open);
                                if(name=="occupied")Invoke(form,"Occupied",87);
                                else if(name=="expired")Invoke(form,"Fail","EXPIRED");
                                else if(name!="joining"){
                                    var response=new Map{{"installed",name!="missing"}};
                                    if(open && name!="missing")response["link"]=new Map{{"running",true}};
                                    if(name=="unsaved")response["save_error"]=true;
                                    else response["saved_target"]=Target;
                                    Invoke(form,"PresentResult",response);
                                }
                            }
                        }
                    }
                }
                SaveClient(form,"mi-"+name);
            }finally{Field<Timer>(form,"clock").Dispose();}
        }
    }
    static void PersonalDot(string name,string flag,bool compact=false){
        using(var form=new DotSetup()){
            float scale;
            using(var screen=Graphics.FromHwnd(IntPtr.Zero))scale=screen.DpiX/96f;
            form.MinimumSize=Size.Empty;
            form.ClientSize=new Size((int)((compact?752:1152)*scale),(int)((compact?557:736)*scale));
            var head=Field<BindingHeader>(form,"head");
            var panel=(Panel)form.Controls.Cast<Control>().First(c=>c is Night.Surface);
            using(var browser=Field<Control>(form,"view")){
                HideSite(panel,"ChatGPT"); // No external navigation. 
                if(flag!="OPENING" && flag!="SIGN_IN" && flag!="NAME_REQUIRED" && flag!="ERROR" && flag!="UNAVAILABLE")
                    head.Nickname.Text="青禾";
                head.ShowState(flag,"local-example");
                if(name=="consent"||name=="saving"||name=="complete"||compact)head.Consent.Checked=true;
                if(name=="saving")head.Saving(true);
                if(name=="complete")head.Finish();
                head.LayoutFor(form.ClientSize.Width,form.ClientSize.Height);
                form.PerformLayout();
                if(head.Bounds.IntersectsWith(panel.Bounds)||panel.Width<160 || panel.Height<100)
                    throw new InvalidOperationException("Dot geometry "+name);
                SaveClient(form,"dot-"+name);
            }
            Field<Timer>(form,"timer").Dispose();
        }
    }
    static void Calls(string key){
        using(var sheet=new CallPanel("青禾","8352",key=="single",()=>{throw new Exception("no call");},()=>{})){
            sheet.PerformAutoScale();
            sheet.RefreshState(key=="ready"||key=="single",key=="audio",key=="dial"||key=="open");
            if(key=="open")sheet.MarkInterface();
            SaveClient(sheet,"call-"+key);
        }
    }
    static void Consent(){
        using(var form=(Desk)Activator.CreateInstance(typeof(Desk),Flags,null,new object[]{false,null,false,true},null)){
            currentName="band-first";
            if((bool)Invoke(form,"AuthorizeFirstUse",Target))throw new InvalidOperationException();
            foreach(string action in new[]{"checkBand","linkBand","installBand","openBand","updateBand","updateLiveBand","manual","review","change"}){
                currentName="band-"+action;
                Invoke(form,"DeviceConsent",(action=="manual"||action=="review"||action=="change")?"checkBand":action,Target,action!="manual",false,false,false,false);
            }
        }
        currentName=null;
        using(var share=new ConfirmBandShare("",false))SaveClient(share,"share-address");
        using(var share=new ConfirmBandShare(Target,false))SaveClient(share,"share-target");
    }
    static void Installer(bool update){
        string target=Path.Combine(OrbitFolders.Local(),"Programs","OrbitDesk");
        if(update)Directory.CreateDirectory(target);
        if(!Night.EmbeddedFont)throw new InvalidOperationException("Embedded font missing");
        foreach(int phase in new[]{0,1,2,3,4,-1}){
            using(var setup=(Form)Activator.CreateInstance(typeof(OrbitInstaller),true)){
                int n=phase==1?37:phase==2?84:phase==3?97:phase==4?100:0;
                Invoke(setup,"Stage",phase,n,phase<0?(update?"请先结束手环联动、停止语音待机并关闭星眸桌搭，然后重试。":"请检查安装包、可用磁盘空间和安装目录的写入权限。"):null);
                var label=Field<Label>(setup,"desc");
                label.Text=label.Text.Replace(OrbitFolders.Local(),"%LOCALAPPDATA%");
                if(Field<Button>(setup,"install").Enabled!=(phase<=0 || phase==4))throw new InvalidOperationException("Installer action state");
                SaveClient(setup,(update?"update":"install")+(phase==0?"":phase<0?"-error":"-"+phase));
            }
        }
    }
    [STAThread] static int Main(){
        try{
            SetProcessDPIAware();Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
            if((typeof(Night).Attributes & TypeAttributes.BeforeFieldInit)!=0)throw new InvalidOperationException("Uncontrolled DPI capture");
            if(!Night.EmbeddedFont)throw new InvalidOperationException("Missing font");
            using(var screen=Graphics.FromHwnd(IntPtr.Zero)){
                if(Math.Abs(Night.Px(96)-screen.DpiX)>1)throw new InvalidOperationException("Layout cached DPI before activation: "+Night.Px(96)+"/"+screen.DpiX);
            }
            directory=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"images");
            Directory.CreateDirectory(directory);
            OrbitFolders.PrepareRender();
            Environment.SetEnvironmentVariable("ORBIT_DOCK_SUFFIX","8352");
            Environment.SetEnvironmentVariable("ORBIT_PACKAGED",null);
            Environment.SetEnvironmentVariable("ORBIT_DOCK_PIN",null);
            if(Desk.LocalFinish(false)!=null || Desk.LocalFinish(true)!=null)throw new InvalidOperationException();
            foreach(string key in new[]{"intro","accept","request","scan","loading","web","list","selected","verify","joining","occupied",
                "joined","verified","missing","unsaved","review","review-result","error","expired"})Account(key);
            foreach(string phase in new[]{"OPENING","SIGN_IN","NAME_REQUIRED","VERIFYING","WAIT_HEADER","PHONE_ONLY",
                "NAME_ONLY","VERIFIED","SAVE_ERROR","ERROR","UNAVAILABLE"})PersonalDot(phase.ToLowerInvariant(),phase);
            foreach(string phase in new[]{"consent","saving","complete"})PersonalDot(phase,"VERIFIED");
            PersonalDot("compact","VERIFIED",true);
            foreach(string key in new[]{"preparing","ready","single","audio","dial","open"})Calls(key);
            Installer(false);Installer(true);Consent();
            foreach(var action in new[]{"pairNewSpeaker","selectDock","unbindDot","forgetBand","syncPack",
                    "codexPluginAdd","codexPluginRemove","linkPhone","linkPhoneObserve"}){
                bool observe=action=="linkPhoneObserve";
                string value=action=="forgetBand"?"1A2B3C":action=="syncPack"?"dream-blue":"8352";
                using(var prompt=Desk.Decision(observe?"linkPhone":action,value,observe)){
                    var cancel=prompt.CancelButton as Button;
                    if(cancel==null || cancel.DialogResult!=DialogResult.Cancel || prompt.AcceptButton!=null ||
                       prompt.ActiveControl!=cancel || prompt.DialogResult!=DialogResult.None)
                        throw new InvalidOperationException("Unsafe default "+action);
                    SaveClient(prompt,"notice-"+action);
                }
            }
            foreach(bool once in new[]{false,true}){
                int opened=0,sideEffects=0;
                using(var call=new ToolStripMenuItem("呼叫已绑定的 Dot",null,(s,e)=>sideEffects++))
                using(var menu=DotVoice.ControlMenu(once,call,()=>opened++,()=>sideEffects++,()=>sideEffects++,()=>sideEffects++)){
                    if(menu.Items[0].Name!="desktop" || menu.Items["hangup"].Text!="挂断当前 Dot 通话")
                        throw new InvalidOperationException("Wrong tray entry");
                    menu.Items["desktop"].PerformClick();
                    if(opened!=1 || sideEffects!=0)throw new InvalidOperationException("Unsafe desktop action");
                    menu.Items["hangup"].Enabled=once;
                    menu.AutoSize=false;menu.Size=menu.GetPreferredSize(Size.Empty);
                    Save(menu,once?"tray-once":"tray");
                }
            }
            Console.WriteLine("NATIVE_ACCEPTANCE_OK");
            return 0;
        }catch(Exception e){
            Console.Error.WriteLine(e.ToString());return 1;
        }
    }
}
