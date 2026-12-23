using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

static class DotProfile {
    public const string DirectoryUrl="https://chatgpt.com/dots";
    public static bool SignIn(Uri u){
        return u==null || u.Host!="chatgpt.com" ||
            u.AbsolutePath.StartsWith("/auth/",StringComparison.OrdinalIgnoreCase) ||
            u.AbsolutePath.Equals("/login",StringComparison.OrdinalIgnoreCase);
    }
    static readonly string Local=OrbitFolders.Local();
    static readonly string OldLink=Path.Combine(Local,"OrbitMimi","mimi.v1");
    public static readonly string Root=File.Exists(OldLink)?Path.GetDirectoryName(OldLink):Path.Combine(Local,"OrbitDesk","Dot");
    public static readonly string PriorLink=Path.Combine(Local,"OrbitDesk","Dot","choice.v2");
    public static readonly string Link=Path.Combine(Local,"OrbitDesk","Dot","choice.v3");
    public static readonly string Disabled=Path.Combine(Local,"OrbitDesk","Dot","unbound");
    public static bool Bound(){return !File.Exists(Disabled) && (File.Exists(Link)||File.Exists(PriorLink)||File.Exists(OldLink));}
    public static bool ValidName(string nickname){
        return !String.IsNullOrWhiteSpace(nickname) && nickname.Length<=64 &&
          !Regex.IsMatch(nickname,@"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]");
    }
    public static string Argument(string nickname){
        if(!ValidName(nickname))throw new ArgumentException();
        // UTF-8 with a fixed alphabet keeps all names (including quotes) data-only.
        var value=Convert.ToBase64String(new UTF8Encoding(false,true).GetBytes(nickname));
        return "new TextDecoder().decode(Uint8Array.from(atob('"+value+"'),ch=>ch.charCodeAt(0)))";
    }
    public static string StatusPath(){return Path.Combine(Path.GetDirectoryName(Link),"binding.status");}
    public static bool Conversation(string address){
        Uri u;
        if(!Uri.TryCreate(address,UriKind.Absolute,out u) || u.Scheme!="https" || u.Host!="chatgpt.com"
           || !u.IsDefaultPort || u.UserInfo!="")return false;
        return !Regex.IsMatch(u.AbsolutePath,@"^/(auth|login|logout|share|settings|backend-api|api|oauth|signup|payments)(/|$)",RegexOptions.IgnoreCase);
    }
    public static string Select(string address){
        if(!Conversation(address))return null;
        return DotUrl(address)??DirectoryUrl;
    }
    public static string DotUrl(string address) {
        Uri u;
        if(!Uri.TryCreate(address,UriKind.Absolute,out u) || u.Scheme!="https" || u.Host!="chatgpt.com" ||
           !u.IsDefaultPort || u.UserInfo!="" || !Regex.IsMatch(u.AbsolutePath,@"^/(?:dots?|c|g|personal)(?:/[a-zA-Z0-9_-]{1,160}){0,5}/?$"))
            return null;
        string path=u.AbsolutePath.TrimEnd('/');
        if(Regex.IsMatch(path,@"/(new|create|settings|explore|discover|manage|directory|login|auth|share|edit)(/|$)",RegexOptions.IgnoreCase))return null;
        return "https://chatgpt.com"+path;
    }
    public static bool Allowed(string link){
        Uri u;
        if(!Uri.TryCreate(link,UriKind.Absolute,out u) || u.Scheme!="https" || !u.IsDefaultPort || u.UserInfo!="")return false;
        var h=u.Host.ToLowerInvariant();
        return h=="chatgpt.com" || h.EndsWith(".chatgpt.com") || h=="openai.com" || h.EndsWith(".openai.com") ||
            h=="accounts.google.com" || h=="login.live.com" || h=="login.microsoftonline.com" || h=="appleid.apple.com";
    }
    public static async Task<CoreWebView2> Init(WebView2 view,bool setup){
        Directory.CreateDirectory(Root);
        var env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(Root,"WebView"));
        await view.EnsureCoreWebView2Async(env);
        var web=view.CoreWebView2;
        // Clear a stale microphone grant from an interrupted call before any
        // login navigation. Only the dedicated conversation host may opt in.
        if(setup)await web.Profile.SetPermissionStateAsync(CoreWebView2PermissionKind.Microphone,"https://chatgpt.com",CoreWebView2PermissionState.Default);
        web.IsMuted=true;
        var s=web.Settings;
        s.AreDevToolsEnabled=false; s.AreHostObjectsAllowed=false; s.IsWebMessageEnabled=false;
        s.IsGeneralAutofillEnabled=false; s.IsPasswordAutosaveEnabled=false;
        s.AreDefaultContextMenusEnabled=false; s.AreBrowserAcceleratorKeysEnabled=false;
        s.AreDefaultScriptDialogsEnabled=setup;
        web.NavigationStarting+=(o,a)=>{if(!Allowed(a.Uri))a.Cancel=true;};
        web.NewWindowRequested+=(o,a)=>{a.Handled=true;if(setup && a.IsUserInitiated && Allowed(a.Uri))web.Navigate(a.Uri);};
        web.DownloadStarting+=(o,a)=>{a.Cancel=true;};
        web.LaunchingExternalUriScheme+=(o,a)=>{a.Cancel=true;};
        return web;
    }
    public static void Save(string address,string name){
        var canonical=DotUrl(address);
        if(canonical==null||!ValidName(name)||!DockTarget.Valid)throw new ArgumentException();
        var mark=DockTarget.Suffix+"/"+DockTarget.Pin;
        var buf=ProtectedData.Protect(Encoding.UTF8.GetBytes(canonical+"\n"+name.Trim()+"\n"+mark),null,DataProtectionScope.CurrentUser);
        Directory.CreateDirectory(Path.GetDirectoryName(Link));
        var tmp=Link+Guid.NewGuid().ToString("N")+".tmp";
        try{
            File.WriteAllBytes(tmp,buf);
            if(File.Exists(Link))File.Replace(tmp,Link,null);else File.Move(tmp,Link);
            if(File.Exists(Disabled))File.Delete(Disabled);
        }finally{if(File.Exists(tmp))File.Delete(tmp);}
    }
    static string Decode(string data,bool legacy,out string name){
        var parts=data.Split('\n');
        name=null;
        if(parts.Length!=(legacy?1:2))return null;
        // V1 only supported this one explicitly confirmed nickname.
        name=legacy?"Mimi":parts[1];
        return ValidName(name)?DotUrl(parts[0]):null;
    }
    static string DecodePinned(string data,string mark,out string name){
        name=null;
        string[] parts=data.Split('\n');
        if(parts.Length!=3 || parts[2]!=mark)return null;
        return Decode(parts[0]+"\n"+parts[1],false,out name);
    }
    public static string Load(out string name){
        name=null;
        if(!Bound() || !DockTarget.Valid)return null;
        bool pinned=File.Exists(Link),old=!pinned && !File.Exists(PriorLink);
        if(!pinned && DockTarget.Suffix!=DockTarget.Legacy)return null;
        string path=pinned?Link:(old?OldLink:PriorLink);
        if(new FileInfo(path).Length>8192)return null;
        var data=ProtectedData.Unprotect(File.ReadAllBytes(path),null,DataProtectionScope.CurrentUser);
        try{
            string text=new UTF8Encoding(false,true).GetString(data);
            return pinned?DecodePinned(text,DockTarget.Suffix+"/"+DockTarget.Pin,out name):Decode(text,old,out name);
        }
        finally{Array.Clear(data,0,data.Length);}
    }
    public static bool Test(){
        string name;
        return DockTarget.Test() && SignIn(new Uri("https://chatgpt.com/auth/login")) && SignIn(new Uri("https://auth.openai.com/"))
            && !SignIn(new Uri(DirectoryUrl)) && Decode("https://chatgpt.com/dots\n青禾",false,out name)!=null && name=="青禾"
            && DecodePinned("https://chatgpt.com/dots\n青禾\n01AF/xyz","01AF/xyz",out name)!=null && name=="青禾"
            && DecodePinned("https://chatgpt.com/dots\n青禾\n01AF/xyz","01AF/abc",out name)==null
            && DecodePinned("https://chatgpt.com/dots\n青禾\n01AF/xyz","8352/xyz",out name)==null
            && DecodePinned("https://chatgpt.com/dots\n青禾","01AF/xyz",out name)==null
            && Decode("https://chatgpt.com/dots",true,out name)!=null && name=="Mimi"
            && Decode("https://chatgpt.com/dots",false,out name)==null
            && Decode("https://chatgpt.com/dots\nA\nB",false,out name)==null
            && !Argument("a' + 8 + 'b").Contains("' + 8")
            && !ValidName("   ") && !ValidName("A\u202EB")
            && DotUrl("https://chatgpt.com/dots/abc-123?foo#bar")=="https://chatgpt.com/dots/abc-123"
            && DotUrl("https://chatgpt.com/dots/abc/other")!=null
            && DotUrl("https://chatgpt.com/dots/new")==null && DotUrl("https://chatgpt.com/dots/")=="https://chatgpt.com/dots"
            && Select("https://chatgpt.com/other?private=yes")=="https://chatgpt.com/dots"
            && Select("https://chatgpt.com/auth/login")==null
            && DotUrl("https://notchatgpt.com/dots/1234")==null && DotUrl("https://chatgpt.com@bad.org/dots/abc")==null
            && !Allowed("file:///tmp/test") && !Allowed("https://openai.com.example.org/dots/test");
    }
}
