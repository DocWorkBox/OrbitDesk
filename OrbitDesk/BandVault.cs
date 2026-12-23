using System;
using System.IO;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Security.Cryptography;
using Map=System.Collections.Generic.Dictionary<string,object>;

// Only the native desk process sees user-entered device grants. Nothing here
// can turn a pending record into an automatic connection. Automatic resume
// applies to a single completed record. Never choose between profiles.
sealed class BandVault {
    public static bool DirectStart(Map response){
        object link,ok,auth,installed,running,route,state;
        if(response==null || !response.TryGetValue("ok",out ok) || !true.Equals(ok) ||
           !response.TryGetValue("authenticated",out auth) || !true.Equals(auth) ||
           !response.TryGetValue("installed",out installed) || !true.Equals(installed) ||
           !response.TryGetValue("link",out link))return false;
        var fields=link as Map;
        return fields!=null && fields.TryGetValue("running",out running) && true.Equals(running) &&
            fields.TryGetValue("route",out route) && "direct".Equals(route) &&
            fields.TryGetValue("state",out state) &&
            ("LINKED".Equals(state) || "SENT".Equals(state) || "ACK".Equals(state));
    }
    readonly string root,motionHome;
    public BandVault(string folder,string direct=null){
        root=Path.GetFullPath(folder);
        motionHome=direct==null?null:Path.GetFullPath(direct);
    }
    static void RejectLink(string path){
        if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new InvalidDataException();
    }
    string PathFor(string device){
        if(device==null || !Regex.IsMatch(device,@"\A[0-9a-f]{16}\z"))throw new ArgumentException();
        if(Directory.Exists(root))RejectLink(root);
        var path=Path.Combine(root,device+".grant");
        if(File.Exists(path))RejectLink(path);
        return path;
    }
    static byte[] Scope(string id){return Encoding.ASCII.GetBytes("OrbitDesk/Band/N66/v1/"+id);}
    // The display identifier matches the native Bluetooth worker. Keep the
    // address inside this process and the current user's DPAPI-protected file.
    public static string Identifier(long address){
        if(address<=0 || address>=0xffffffffffffL)throw new ArgumentException();
        byte[] head=Encoding.ASCII.GetBytes("OrbitDesk/9NFC/v1");
        var input=new byte[head.Length+6];
        Buffer.BlockCopy(head,0,input,0,head.Length);
        for(int i=0;i<6;i++)input[head.Length+i]=(byte)(address>>(8*(5-i)));
        using(var sha=SHA256.Create()){
            return BitConverter.ToString(sha.ComputeHash(input),0,8).Replace("-","").ToLowerInvariant();
        }
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Search {
        public uint size;
        public int authenticated, remembered, unknown, connected, inquiry;
        public byte timeout;
        public IntPtr radio;
    }
    [StructLayout(LayoutKind.Explicit,Size=560)]
    struct Info {
        [FieldOffset(0)]public uint size;
        [FieldOffset(8)]public long address;
    }
    [DllImport("bthprops.cpl",ExactSpelling=true,SetLastError=true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    static extern IntPtr BluetoothFindFirstDevice(ref Search search,ref Info info);
    [DllImport("bthprops.cpl",ExactSpelling=true,SetLastError=true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    static extern bool BluetoothFindNextDevice(IntPtr find,ref Info info);
    [DllImport("bthprops.cpl",ExactSpelling=true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    static extern bool BluetoothFindDeviceClose(IntPtr find);
    public static string WithLocation(string id,string key){
        if(key==null || key.Length!=32)return key;
        // No inquiry. Only after the selected device passed its challenge
        // and the user opted in to saving a reconnectable profile.
        var search=new Search{size=(uint)Marshal.SizeOf(typeof(Search)),authenticated=1,
            remembered=1,unknown=1,connected=1,inquiry=0};
        var info=new Info{size=(uint)Marshal.SizeOf(typeof(Info))};
        if(search.size!=40 || info.size!=560)return key;
        var h=BluetoothFindFirstDevice(ref search,ref info);
        if(h==IntPtr.Zero)return key;
        try{
            for(int i=0;i<512;i++){
                if(info.address>0 && info.address<0xffffffffffffL && Identifier(info.address)==id)
                    return key+"."+info.address.ToString("x12");
                info.size=560;
                if(!BluetoothFindNextDevice(h,ref info))break;
            }
        }finally{BluetoothFindDeviceClose(h);}
        return key;
    }
    static bool Valid(string id,string text){
        if(text==null || !Regex.IsMatch(text,@"\A[0-9A-Fa-f]{32}(?:\.[0-9a-f]{12}(?:\.[0-9a-f]{32})?)?\z"))return false;
        if(text.Length==32)return true;
        var address=Convert.ToInt64(text.Substring(33,12),16);
        return address>0 && address<0xffffffffffffL && Identifier(address)==id;
    }
    string Provisional(string id){
        var p=Path.ChangeExtension(PathFor(id),".pending");
        if(File.Exists(p))RejectLink(p);
        return p;
    }
    public bool Pending(string id){return File.Exists(Provisional(id));}
    public bool Has(string id){return File.Exists(PathFor(id)) || Pending(id);}
    public bool Ready(string id){return File.Exists(PathFor(id)) && !Pending(id);}
    public string SingleReady(){
        string candidate=null;
        if(!Directory.Exists(root))return null;
        RejectLink(root);
        int count=0;
        foreach(var file in Directory.EnumerateFiles(root)){
            if(++count>64)return null;
            string ext=Path.GetExtension(file);
            if(ext==".pending")return null;
            if(ext!=".grant")continue;
            string id=Path.GetFileNameWithoutExtension(file);
            if(candidate!=null || !Ready(id))return null;
            candidate=id;
        }
        return candidate;
    }
    // A setting is scoped to one already verified profile generation. It
    // contains no address or secret. Replacing or forgetting a grant resets it.
    string ModeFile(string id){
        string name=Path.ChangeExtension(PathFor(id),".resume");
        if(File.Exists(name))RejectLink(name);
        return name;
    }
    string ModePrefix(string id){return File.GetLastWriteTimeUtc(PathFor(id)).Ticks.ToString(System.Globalization.CultureInfo.InvariantCulture)+" ";}
    public string Preference(string id){
        if(!Ready(id))return "off";
        var path=ModeFile(id);
        if(!File.Exists(path))return null;
        if(new FileInfo(path).Length>48)return "off";
        string text=File.ReadAllText(path,Encoding.ASCII),prefix=ModePrefix(id);
        if(!text.StartsWith(prefix,StringComparison.Ordinal))return "off";
        string value=text.Substring(prefix.Length);
        return value=="follow" || value=="wait"?value:"off";
    }
    public void Preference(string id,string value){
        if(!Ready(id) || (value!="off" && value!="wait" && value!="follow"))throw new InvalidDataException();
        string path=ModeFile(id),temp=Path.Combine(root,Guid.NewGuid().ToString("N")+".tmp");
        var bytes=Encoding.ASCII.GetBytes(ModePrefix(id)+value);
        bool created=false;
        try {
            using(var file=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
                created=true;file.Write(bytes,0,bytes.Length);file.Flush(true);
            }
            if(File.Exists(path))File.Replace(temp,path,null);
            else File.Move(temp,path);
            created=false;
        }finally{if(created && File.Exists(temp))File.Delete(temp);}
    }
    public List<Map> Devices(System.Collections.IEnumerable rows){
        var output=new List<Map>();
        var present=new HashSet<string>(StringComparer.Ordinal);
        foreach(Map item in rows){
            var id=item["device_id"] as string;
            present.Add(id);
            try{item["saved"]=Has(id);item["pending"]=Pending(id);}
            catch{item["saved"]=false;item["pending"]=false;}
            output.Add(item);
        }
        if(!Directory.Exists(root))return output;
        RejectLink(root);
        int left=64;
        // No decryption on list, startup, scan, telemetry or export.
        foreach(var path in Directory.EnumerateFiles(root)){
            if(--left<0)break;
            if(!Regex.IsMatch(Path.GetFileName(path),@"\A[a-f0-9]{16}\.(?:grant|pending)\z"))continue;
            string id=Path.GetFileNameWithoutExtension(path);
            if(!present.Add(id) || !Has(id))continue;
            output.Add(new Map{{"device_id",id},{"name","小米手环 9 NFC"},{"saved",true},
                {"saved_only",true},{"pending",Pending(id)},{"paired",false},{"connected",false},
                {"remembered",false},{"model_confirmed",false}});
        }
        return output;
    }
    public bool Complete(string id,bool verified){
        if(!verified || !Pending(id))return false;
        if(File.Exists(PathFor(id)) || Read(id).Length!=78)throw new InvalidDataException();
        File.Move(Provisional(id),PathFor(id));
        return true;
    }
    public void Forget(string id){
        string path=PathFor(id), pending=Provisional(id);
        var mode=ModeFile(id);
        if(motionHome!=null && Directory.Exists(motionHome)){
            RejectLink(motionHome);
            var choice=Path.Combine(motionHome,"gesture-"+id+".json");
            if(File.Exists(choice)){RejectLink(choice);File.Delete(choice);}
        }
        if(File.Exists(mode))File.Delete(mode);
        if(File.Exists(path))File.Delete(path);
        if(File.Exists(pending))File.Delete(pending);
        if(Has(id))throw new IOException();
    }
    public bool SaveAfterCheck(string id,string grant,bool remember,bool verified,bool replace=true){
        if(!remember || !verified)return false;
        var path=PathFor(id);
        if(Pending(id) || !Valid(id,grant))throw new ArgumentException();
        var bytes=Encoding.ASCII.GetBytes(grant);
        byte[] enc;
        try {enc=ProtectedData.Protect(bytes,Scope(id),DataProtectionScope.CurrentUser);}
        finally {Array.Clear(bytes,0,bytes.Length);}
        Directory.CreateDirectory(root);RejectLink(root);
        var tmp=Path.Combine(root,Guid.NewGuid().ToString("N")+".tmp");
        bool created=false;
        try{
            using(var f=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
                created=true;f.Write(enc,0,enc.Length);f.Flush(true);
            }
            if(Has(id)){
                if(!replace || Pending(id))throw new IOException();
                File.Replace(tmp,path,null);
            }
            else File.Move(tmp,path);
            created=false;
        }finally{if(created && File.Exists(tmp))File.Delete(tmp);}
        return true;
    }
    public string Read(string id){
        var path=PathFor(id);
        if(Pending(id)){
            if(File.Exists(path))throw new InvalidDataException();
            path=Provisional(id);
        }
        byte[] enc;
        using(var file=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)){
            if(file.Length<32 || file.Length>8192)throw new InvalidDataException();
            using(var reader=new BinaryReader(file))enc=reader.ReadBytes((int)file.Length);
        }
        var raw=ProtectedData.Unprotect(enc,Scope(id),DataProtectionScope.CurrentUser);
        try{
            if(raw.Length!=32 && raw.Length!=45 && raw.Length!=78)throw new InvalidDataException();
            var text=Encoding.ASCII.GetString(raw);
            if(!Valid(id,text))throw new InvalidDataException();
            return text;
        }finally{Array.Clear(raw,0,raw.Length);}
    }
}

sealed class BandRecovery {
    int failures;
    long next,learn;
    string followed=null;
    static string Read(Map row,string key){
        object field;
        return row.TryGetValue(key,out field)?field as string??"":"";
    }
    static int Serial(Map row,string key){
        object value;
        return row.TryGetValue(key,out value) && value is int?(int)value:0;
    }
    // A local change token, never sent to the browser. A steady response
    // stream must not run device/audio enumeration for every animation tick.
    public static string Signal(Map row){
        string state=Read(row,"state"),evt=Read(row,"last_event");
        if((state=="SENT" || state=="ACK") && HadReceipt(row))state="live";
        if(evt!="exit" && evt!="hide" && evt!="gap")evt="";
        return Read(row,"route")+"|"+state+"|"+evt+"|"+Read(row,"sense")+"|"+
            Serial(row,"version")+"|"+Serial(row,"gesture_seq")+"|"+Read(row,"end");
    }
    // Recheck the exact attempt after taking the radio gate. The worker
    // independently holds the exclusive session lock before opening a socket.
    public static bool SameAttempt(Map previous,Map row,bool observe){
        if(previous==null || row==null || Read(previous,"route")!="direct" || Read(row,"route")!="direct")return false;
        foreach(string key in new[]{"handoff","state","end","error"})
            if(Read(row,key)!=Read(previous,key))return false;
        string state=Read(row,"state");
        if(state=="OFF" || state=="ERROR")
            return Allow("direct",false,Read(row,"end"),Read(row,"error"),observe,HadReceipt(row));
        return Serial(row,"ack")==Serial(previous,"ack") && Serial(row,"frames")==Serial(previous,"frames")
            && (state=="STARTING" || state=="LINKED" || state=="SENT" || state=="ACK" || state=="RECOVERING");
    }
    // Clock values are monotonic milliseconds. File age is only an initial
    // filter. Native and worker locks both have to pass before a real dial.
    public string Next(Map row,string mode,double age,long now){
        if(mode=="off" || row==null || age<0 || Read(row,"route")!="direct")return "wait";
        string state=Read(row,"state"),generation=Read(row,"handoff");
        if(state=="ACK" && age<18){
            failures=0;next=0;
            if(generation.Length==88 && generation!=followed && now>=learn){
                learn=now+12000;
                return "learn";
            }
            return "wait";
        }
        bool dropout=state=="ERROR" && Read(row,"end")=="error" && HadReceipt(row) &&
            (Read(row,"error")=="DISCONNECTED" || Read(row,"error")=="TRANSPORT_ERROR" || Read(row,"error")=="RECEIPT_LOST");
        if((mode!="wait" && mode!="follow") || now<next || age<(dropout?1:Delay(0)))return "wait";
        if(state=="OFF" || state=="ERROR"){
            string end=Read(row,"end");
            if(!Allow("direct",false,end,Read(row,"error"),mode=="wait",HadReceipt(row)))return "wait";
            if(end=="hide" && age<16)return "wait";
        }else if(age<40 || (state!="STARTING" && state!="LINKED" && state!="SENT" &&
                  state!="ACK" && state!="RECOVERING"))return "wait";
        return "resume";
    }
    public void Learned(Map row){followed=Read(row,"handoff");}
    public void Result(bool success,long now){
        failures=success?0:Math.Min(5,failures+1);
        next=now+1000L*Delay(failures);
    }
    public static int Delay(int attempts){
        return attempts<=0?4:attempts==1?15:attempts==2?45:attempts==3?90:180;
    }
    public static bool HadReceipt(Map row){
        object count;
        return row.TryGetValue("ack",out count) && ((count is int && (int)count>0) || (count is long && (long)count>0));
    }
    public static bool Allow(string route,bool running,string end,string error,bool observe,bool hadReceipt=false){
        if(running || route!="direct")return false;
        if(end=="hide")return !observe && error=="";
        if(end!="" && end!="error" && end!="lost_process")return false;
        return (error=="" && end=="") || error=="BAND_DIAL_TIMEOUT" || error=="LINK_OFFLINE" ||
               error=="RECEIPT_LOST" || error=="BAND_DIAL_FAILED" || error=="DEVICE_NOT_FOUND" ||
               error=="RADIO_UNAVAILABLE" || error=="DEVICE_BUSY" ||
               (hadReceipt && (error=="TRANSPORT_ERROR" || error=="DISCONNECTED"));
    }
}
