using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

// Separate, muted host. Its sole output is a bounded process exit code.
// No commands, account input, phone control, device preparation or storage API.
sealed class BindingCheck:Form {
    readonly WebView2 view=new WebView2();
    readonly string target,argument;
    readonly System.Windows.Forms.Timer deadline=new System.Windows.Forms.Timer();
    readonly int attempts;
    int revision,code=6;
    bool closing;
    ulong navigation;
    CoreWebView2 web;
    string script;
    protected override bool ShowWithoutActivation {get{return true;}}
    protected override CreateParams CreateParams{
        get{var p=base.CreateParams;p.ExStyle|=0x08000000|0x80|0x20;return p;}
    }
    internal int Result {get{return code;}}
    internal BindingCheck(string address,string expected,int samples){
        target=address;argument=DotProfile.Argument(expected);attempts=samples;
        FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;StartPosition=FormStartPosition.Manual;
        Bounds=new Rectangle(SystemInformation.VirtualScreen.Left-1400,SystemInformation.VirtualScreen.Top-1100,1160,860);
        Opacity=0;view.Dock=DockStyle.Fill;Controls.Add(view);
        deadline.Interval=26000;deadline.Tick+=(s,e)=>Finish(6);
        Shown+=async(s,e)=>{
            deadline.Start();
            try{
                script=File.ReadAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"identity.js"),Encoding.UTF8);
                web=await DotProfile.Init(view,false);
                if(closing)return;
                web.IsMuted=true;
                web.PermissionRequested+=(o,a)=>{a.SavesInProfile=false;a.State=CoreWebView2PermissionState.Deny;};
                web.BasicAuthenticationRequested+=(o,a)=>{a.Cancel=true;Finish(7);};
                web.ProcessFailed+=(o,a)=>Finish(6);
                // Refuse to navigate with a previously persisted input grant.
                // The ordinary setup window can clear a stale mic permission.
                foreach(var item in await web.Profile.GetNonDefaultPermissionSettingsAsync()){
                    if(item.PermissionState==CoreWebView2PermissionState.Allow &&
                       (item.PermissionKind==CoreWebView2PermissionKind.Microphone ||
                        item.PermissionKind==CoreWebView2PermissionKind.Camera)){
                        Finish(11);return;
                    }
                }
                if(closing)return;
                web.NavigationStarting+=(o,a)=>{
                    ++revision;navigation=a.NavigationId;
                    if(!Accept(a.Uri))a.Cancel=true;
                };
                web.SourceChanged+=(o,a)=>{++revision;if(!closing)Accept(web.Source);};
                web.NavigationCompleted+=async(o,a)=>{
                    if(closing || navigation!=a.NavigationId)return;
                    if(!a.IsSuccess){
                        switch(a.WebErrorStatus.ToString()){
                          case "CertificateCommonNameIsIncorrect":case "CertificateExpired":case "CertificateIsInvalid":
                          case "CertificateRevoked":case "ClientCertificateContainsErrors":
                            Finish(a.HttpStatusCode==0?12:6);return;
                          default:Finish(6);return;
                        }
                    }
                    try{await CheckHeader(a.NavigationId);}catch{Finish(6);}
                };
                web.Navigate(target);
            }catch{Finish(6);}
        };
        FormClosed+=(s,e)=>{closing=true;deadline.Stop();deadline.Dispose();};
    }
    bool Accept(string url){
        if(closing)return false;
        Uri u;
        if(!Uri.TryCreate(url,UriKind.Absolute,out u)){Finish(10);return false;}
        if(DotProfile.SignIn(u)){Finish(7);return false;}
        string selected=DotProfile.Select(url);
        if(selected==null || (target!=DotProfile.DirectoryUrl && selected!=target)){
            Finish(10);return false;
        }
        return true;
    }
    async Task CheckHeader(ulong id){
        string prior=null;
        int previous=-1,last=10;
        for(int i=0;i<attempts;i++){
            await Task.Delay(360);
            if(closing || id!=navigation || !Accept(web.Source))return;
            var address=web.Source;
            int before=revision;
            // Only the same top-of-page predicate as the binding form.
            string value=await web.ExecuteScriptAsync(script+"("+argument+")");
            if(closing || id!=navigation)return;
            if(before!=revision || web.Source!=address){prior=null;last=10;continue;}
            if(value=="\"VERIFIED\""){
                if(prior==address && previous==revision){Finish(0);return;}
                prior=address;previous=revision;last=10;
            }else{
                prior=null;
                last=value=="\"PHONE_ONLY\""?8:value=="\"NAME_ONLY\""?9:10;
            }
        }
        if(!closing && id==navigation)Finish(last);
    }
    void Finish(int outcome){
        if(closing || IsDisposed)return;
        closing=true;code=outcome;
        deadline.Stop();BeginInvoke((Action)Close);
    }
    internal static int Inspect(){
        bool setup,voice;
        try{
            using(var mine=new Mutex(true,@"Local\OrbitDotSetupV3",out setup)){
                if(!setup)return 4;
                using(var guard=new Mutex(true,@"Local\OrbitDotVoiceV1",out voice)){
                    if(!voice)return 4;
                    string name;
                    var address=DotProfile.Load(out name);
                    if(address==null)return 5;
                    Application.EnableVisualStyles();
                    using(var check=new BindingCheck(address,name,42)){
                        Application.Run(check);return check.Result;
                    }
                }
            }
        }catch(System.Security.Cryptography.CryptographicException){return 5;}
        catch{return 6;}
    }
}
