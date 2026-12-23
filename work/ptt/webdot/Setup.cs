using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class DotSetup:Form {
    readonly WebView2 view=new WebView2();
    readonly BindingHeader head=new BindingHeader(DockTarget.Suffix);
    readonly System.Windows.Forms.Timer timer=new System.Windows.Forms.Timer();
    CoreWebView2 web;
    string prior="";
    bool ready=false,testing=false,saving=false;
    int revision;
    ulong navId;
    readonly string check=File.ReadAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"identity.js"),Encoding.UTF8);
    protected override bool ShowWithoutActivation { get{return true;} }
    static void State(string value) {
        try{Directory.CreateDirectory(Path.GetDirectoryName(DotProfile.StatusPath()));File.WriteAllText(DotProfile.StatusPath(),value,Encoding.ASCII);}catch{}
    }
    void Present(string flag,string selection){
        head.ShowState(flag,selection);
        if(prior!=flag){prior=flag;State(flag);}
    }
    async void UpdateStatus(){
        if(web==null || !ready || testing || saving || IsDisposed)return;
        int before=revision;
        Uri u;
        string link=DotProfile.Select(web.Source);
        string expected=head.Nickname.Text.Trim();
        bool login=!Uri.TryCreate(web.Source,UriKind.Absolute,out u) || DotProfile.SignIn(u);
        Text="星眸桌搭  ·  绑定 Dot    •    "+(u==null?"":u.Host);
        if(login){Present("SIGN_IN",null);return;}
        if(!DotProfile.ValidName(expected)){Present("NAME_REQUIRED",null);return;}
        if(link==null){Present("SELECT_DOT",null);return;}
        testing=true;
        string tag="NO_MATCH";
        try{tag=(await web.ExecuteScriptAsync(check+"("+DotProfile.Argument(expected)+")")).Trim('"');}
        catch{}finally{testing=false;}
        if(IsDisposed || !ready || saving || before!=revision || expected!=head.Nickname.Text.Trim()
           || link!=DotProfile.Select(web.Source))return;
        if(tag=="VERIFIED" || tag=="NAME_ONLY")Present(tag,link);
        else Present(tag=="PHONE_ONLY"?"PHONE_ONLY":"WAIT_HEADER",null);
    }
    async void BindSelected(object sender,EventArgs e){
        if(!ready || saving || web==null || IsDisposed)return;
        string expected=head.Nickname.Text.Trim(), link=DotProfile.Select(web.Source);
        if(!DotProfile.ValidName(expected)||!head.CanSubmit(link))return;
        int before=++revision;
        saving=true;head.Saving(true);
        try {
            string tag=(await web.ExecuteScriptAsync(check+"("+DotProfile.Argument(expected)+")")).Trim('"');
            if(IsDisposed || !ready || before!=revision || expected!=head.Nickname.Text.Trim()
               || link!=DotProfile.Select(web.Source) || !head.CanSubmit(link))return;
            if(tag!="VERIFIED" && tag!="NAME_ONLY"){
                Present(tag=="PHONE_ONLY"?"PHONE_ONLY":"WAIT_HEADER",null);
                return;
            }
            DotProfile.Save(link,expected);timer.Stop();ready=false;
            State("BOUND");
            head.Finish();
            await System.Threading.Tasks.Task.Delay(1500);
            if(!IsDisposed)Close();
        }catch{
            if(!IsDisposed && before==revision){
                Present("SAVE_ERROR",null);
            }
        }finally{
            saving=false;
            if(!IsDisposed)head.Saving(false);
        }
    }
    internal DotSetup(){
        Text="星眸桌搭  ·  绑定 Dot";StartPosition=FormStartPosition.CenterScreen;
        AutoScaleMode=AutoScaleMode.None;Night.Apply(this);
        float scale;
        using(var screen=Graphics.FromHwnd(IntPtr.Zero))scale=Math.Max(1f,screen.DpiX/96f);
        var area=Screen.PrimaryScreen.WorkingArea;
        MinimumSize=new Size(Math.Min(area.Width,(int)(672*scale)),Math.Min(area.Height,(int)(505*scale)));
        Size=new Size(Math.Min(area.Width-24,(int)(1190*scale)),Math.Min(area.Height-24,(int)(795*scale)));
        Font=Night.Type();Padding=new Padding(0,0,(int)(14*scale),(int)(14*scale));
        var pane=new Night.Surface{Dock=DockStyle.Fill,Padding=new Padding(0)};
        view.Dock=DockStyle.Fill;view.DefaultBackgroundColor=Night.Card;
        pane.Controls.Add(view);
        head.Dock=DockStyle.Top;Controls.Add(pane);Controls.Add(head);
        EventHandler layout=(s,e)=>{
            if(WindowState==FormWindowState.Minimized)return;
            bool vertical=ClientSize.Width>=(int)(970*scale) && ClientSize.Height>=(int)(552*scale);
            if(Padding.Left!=(vertical?0:(int)(14*scale)))Padding=new Padding(vertical?0:(int)(14*scale),0,(int)(14*scale),(int)(14*scale));
            head.LayoutFor(ClientSize.Width,ClientSize.Height);
        };
        ClientSizeChanged+=layout;layout(null,EventArgs.Empty);
        head.Home.Click+=(o,a)=>{if(web!=null&&!saving)web.Navigate(DotProfile.DirectoryUrl);};
        head.Nickname.TextChanged+=(o,a)=>{++revision;prior="";};
        head.Bind.Click+=BindSelected;
        timer.Interval=600;timer.Tick+=(o,a)=>{if(prior!="SAVE_ERROR")UpdateStatus();};
        Shown+=async(o,a)=>{
            try{
                State("OPENING");
                web=await DotProfile.Init(view,true);
                if(IsDisposed)return;
                // Ask the page to use its own dark theme, never inject styling.
                try{web.Profile.PreferredColorScheme=CoreWebView2PreferredColorScheme.Dark;}catch(NotImplementedException){}
                web.PermissionRequested+=(s,e)=>{e.State=CoreWebView2PermissionState.Deny;e.SavesInProfile=false;};
                web.NavigationStarting+=(s,e)=>{
                    ++revision;ready=false;navId=e.NavigationId;
                    Present("OPENING",null);
                };
                // The official page can change Dot without a full navigation. Invalidate
                // the checkbox immediately, including while the final check is pending.
                web.SourceChanged+=(s,e)=>{++revision;Present("OPENING",null);};
                web.NavigationCompleted+=(s,e)=>{
                    if(e.NavigationId!=navId)return;
                    ready=e.IsSuccess || e.WebErrorStatus==CoreWebView2WebErrorStatus.OperationCanceled && DotProfile.Select(web.Source)!=null;
                    if(ready)UpdateStatus();
                    else {Present("ERROR",null);State("NAV_"+e.WebErrorStatus.ToString());}
                };
                web.Navigate(DotProfile.DirectoryUrl);timer.Start();
            }catch(Exception ex){
                if(!IsDisposed){Present("UNAVAILABLE",null);State("ERROR_"+ex.GetType().Name);}
            }
        };
        FormClosed+=(o,e)=>{++revision;ready=false;timer.Stop();timer.Dispose();if(!DotProfile.Bound())State("CLOSED");};
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] static int Main(string[] args) {
        if(args.Length!=1)return 2;
        if(!OrbitFolders.Ready())return 17;
        if(args[0]=="--check-binding")return BindingCheck.Inspect();
        if(args[0]=="--self-test")return DotProfile.Test()?0:3;
        if(args[0]!="--setup" || !DockTarget.Valid)return 2;
        bool owner;
        using(var guard=new Mutex(true,@"Local\OrbitDotSetupV3",out owner)) {
            if(!owner)return 4;
            SetProcessDPIAware();Application.EnableVisualStyles();
            Application.Run(new DotSetup());
        }
        return 0;
    }
}
