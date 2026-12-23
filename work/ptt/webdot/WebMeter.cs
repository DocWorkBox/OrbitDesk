// x64, MTA. Only endpoint/session metadata and a zero/nonzero indication
// from the designated WebView2 browser's dock render sessions. No capture meter or audio clients.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

internal static class WebMeter {
    static readonly string Dock = DockTarget.Label;
    const int MultipleOwners = 0x0889000D; // AUDCLNT_S_NO_SINGLE_PROCESS

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Enumerator {}
    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevices {
        void EnumAudioEndpoints(int flow,uint states,out ICollection result);
        void GetDefaultAudioEndpoint(int flow,int role,out IDevice endpoint);
    }
    [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICollection {
        void GetCount(out uint n);
        void Item(uint i,out IDevice endpoint);
    }
    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevice {
        void Activate(ref Guid iid,uint context,IntPtr args,[MarshalAs(UnmanagedType.IUnknown)] out object value);
        void OpenPropertyStore(uint mode,out IProperties store);
    }
    [StructLayout(LayoutKind.Sequential)] struct Key {public Guid fmtid; public uint pid;}
    [StructLayout(LayoutKind.Explicit,Size=24)] struct Value {
        [FieldOffset(0)] public ushort type;
        [FieldOffset(8)] public IntPtr text;
    }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IProperties {
        void GetCount(out uint count);
        void GetAt(uint index,out Key key);
        void GetValue(ref Key key,out Value val);
    }
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref Value v);
    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IManager2 {
        void GetAudioSessionControl(); void GetSimpleAudioVolume();
        void GetSessionEnumerator(out ISessions list);
    }
    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISessions {
        void GetCount(out int count);
        void GetSession(int i,out IControl session);
    }
    [ComImport, Guid("F4B1A599-7266-4319-A8CA-E70ACB11E8CD"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IControl {
        void GetState(out int state);
    }
    [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IControl2 {
        // Unused methods preserve the COM vtable slots. Do not read display names.
        void GetState(); void GetDisplayName(); void SetDisplayName(); void GetIconPath();
        void SetIconPath(); void GetGroupingParam(); void SetGroupingParam();
        void RegisterNotification(); void UnregisterNotification();
        void GetSessionIdentifier(); void GetSessionInstanceIdentifier();
        [PreserveSig] int GetProcessId(out uint pid);
        [PreserveSig] int IsSystemSoundsSession();
    }
    [ComImport, Guid("C02216F6-8C67-4B5B-9D00-D008E73E0064"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMeter {
        [PreserveSig] int GetPeakValue(out float peak);
    }
    [DllImport("kernel32.dll",ExactSpelling=true,SetLastError=true)]
    static extern IntPtr OpenProcess(uint access,bool inherit,uint pid);
    [DllImport("kernel32.dll",ExactSpelling=true)] static extern bool CloseHandle(IntPtr h);
    [DllImport("kernel32.dll",ExactSpelling=true)] static extern IntPtr GetStdHandle(int slot);
    [DllImport("kernel32.dll",ExactSpelling=true)]
    static extern bool WriteFile(IntPtr output,byte[] bytes,int count,out int sent,IntPtr overlapped);
    [DllImport("kernel32.dll",ExactSpelling=true,CharSet=CharSet.Unicode)]
    static extern bool QueryFullProcessImageNameW(IntPtr handle,uint flags,StringBuilder name,ref uint size);
    [DllImport("kernel32.dll",ExactSpelling=true)] static extern uint WaitForSingleObject(IntPtr handle,uint timeout);
    [DllImport("kernel32.dll",ExactSpelling=true)] static extern bool ProcessIdToSessionId(uint pid,out uint session);
    [DllImport("kernel32.dll",ExactSpelling=true)] static extern uint GetCurrentProcessId();
    [DllImport("wtsapi32.dll",ExactSpelling=true)]
    static extern bool WTSQuerySessionInformationW(IntPtr server,uint session,int kind,out IntPtr info,out uint length);
    [DllImport("wtsapi32.dll",ExactSpelling=true)] static extern void WTSFreeMemory(IntPtr info);

    static bool ActiveSession(uint expected,int level,int actual,int state,int flags) {
        return expected!=0 && level==1 && actual==expected && state==0 && flags==1;
    }
    static bool Unlocked() {
        uint session,length;
        IntPtr info;
        if(!ProcessIdToSessionId(GetCurrentProcessId(),out session) ||
           !WTSQuerySessionInformationW(IntPtr.Zero,session,25,out info,out length))return false;
        try {
            // x64 WTSINFOEXW, Level1. Locked, disconnected and unknown all deny standby.
            return IntPtr.Size==8 && info!=IntPtr.Zero && length>=20 &&
                ActiveSession(session,Marshal.ReadInt32(info),Marshal.ReadInt32(info,8),
                                      Marshal.ReadInt32(info,12),Marshal.ReadInt32(info,16));
        } finally { if(info!=IntPtr.Zero)WTSFreeMemory(info); }
    }

    // The browser PID comes from CoreWebView2.BrowserProcessId, not the UI
    // host PID. A standalone copy of Edge or another embedded WebView2 uses
    // the same executable, so neither the basename nor the path is enough.
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
    struct ProcessEntry {
        public uint size, usage, pid;
        public UIntPtr heap;
        public uint module, threads, parent;
        public int priority;
        public uint flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=260)] public string ignored;
    }
    [DllImport("kernel32.dll",ExactSpelling=true)]
    static extern IntPtr CreateToolhelp32Snapshot(uint flags, uint pid);
    [DllImport("kernel32.dll",ExactSpelling=true, CharSet=CharSet.Unicode)]
    static extern bool Process32FirstW(IntPtr snapshot,ref ProcessEntry entry);
    [DllImport("kernel32.dll",ExactSpelling=true, CharSet=CharSet.Unicode)]
    static extern bool Process32NextW(IntPtr snapshot,ref ProcessEntry entry);
    [DllImport("kernel32.dll",ExactSpelling=true)]
    static extern bool GetProcessTimes(IntPtr process,out long born,out long end,out long kernel,out long user);

    sealed class BrowserTree : IDisposable {
        sealed class ProcessLease : IDisposable {
            internal readonly IntPtr handle;
            internal readonly long born;
            internal bool included,keys;
            internal ProcessLease(IntPtr h,long created) {handle=h; born=created;}
            internal bool Alive {get {return WaitForSingleObject(handle,0)==258;}}
            public void Dispose() { CloseHandle(handle); }
        }

        readonly uint root, session;
        readonly string image;
        readonly ProcessLease browser;
        readonly Dictionary<uint,ProcessLease> cache=new Dictionary<uint,ProcessLease>();

        BrowserTree(uint id,uint sid,string exe,ProcessLease process) {
            root=id;session=sid;image=exe;browser=process;
        }
        internal bool Alive {get {return browser.Alive;}}
        static readonly string KeyImage=Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"..","DockKeys.exe"));
        internal static bool SameParent(uint left,uint right,Dictionary<uint,uint> parents){
            uint a,b;
            return left!=right && left!=0 && right!=0 && parents.TryGetValue(left,out a)
                && parents.TryGetValue(right,out b) && a!=0 && a==b;
        }
        internal bool IsKeySibling(uint id){
            ProcessLease lease;
            return cache.TryGetValue(id,out lease) && lease.keys && lease.Alive && !lease.included;
        }
        internal static bool IsRuntime(string name,string expected) {
            return !String.IsNullOrEmpty(name) && Path.IsPathRooted(name) &&
                String.Equals(Path.GetFileName(name),"msedgewebview2.exe",StringComparison.OrdinalIgnoreCase) &&
                (expected==null || String.Equals(name,expected,StringComparison.OrdinalIgnoreCase));
        }

        static ProcessLease Acquire(uint id,uint session,out string name) {
            name=null;
            if(id==0 || session==0)return null;
            IntPtr h=OpenProcess(0x101000,false,id); // QUERY_LIMITED_INFORMATION + SYNCHRONIZE
            if(h==IntPtr.Zero)return null;
            try {
                long born,end,kernel,user;
                uint sid;
                var path=new StringBuilder(512);
                uint size=(uint)path.Capacity;
                if(!ProcessIdToSessionId(id,out sid) || sid!=session ||
                   !GetProcessTimes(h,out born,out end,out kernel,out user) ||
                   !QueryFullProcessImageNameW(h,0,path,ref size) ||
                   WaitForSingleObject(h,0)!=258)return null;
                name=path.ToString();
                var lease=new ProcessLease(h,born);
                h=IntPtr.Zero;
                return lease;
            } finally { if(h!=IntPtr.Zero)CloseHandle(h); }
        }
        internal static BrowserTree Open(uint id) {
            uint session;
            if(!ProcessIdToSessionId(GetCurrentProcessId(),out session))return null;
            string name;
            var browser=Acquire(id,session,out name);
            if(browser==null)return null;
            if(IsRuntime(name,null))return new BrowserTree(id,session,name,browser);
            browser.Dispose();
            return null;
        }

        // A toolhelp snapshot is only needed for a new active audio PID whose
        // image already matches our browser. Nothing from it is logged.
        static Dictionary<uint,uint> Parents() {
            var map=new Dictionary<uint,uint>();
            IntPtr snap=CreateToolhelp32Snapshot(2,0); // TH32CS_SNAPPROCESS
            if(snap==new IntPtr(-1))return map;
            try {
                var row=new ProcessEntry{size=(uint)Marshal.SizeOf(typeof(ProcessEntry))};
                if(Process32FirstW(snap,ref row)) {
                    do {
                        if(row.pid!=0)map[row.pid]=row.parent;
                    } while(Process32NextW(snap,ref row));
                }
            } finally {CloseHandle(snap);}
            return map;
        }

        // Stop at the pinned browser. Reject orphaned and recycled parents,
        // cycles, missing metadata, mixed binaries and cross-session trees.
        internal static bool Related(uint root,long born,uint id,long created,
                  Dictionary<uint,uint> parents,Func<uint,long> getBorn) {
            if(root==0 || born<=0 || created<born)return false;
            var seen=new HashSet<uint>();
            for(int i=0;i<16;i++) {
                if(id==root)return created==born;
                uint parent;
                if(id==0 || !seen.Add(id) || !parents.TryGetValue(id,out parent) || parent==0)return false;
                long stamp=parent==root ? born : getBorn(parent);
                if(stamp<born || stamp>created)return false;
                id=parent;
                created=stamp;
            }
            return false;
        }
        long ParentBorn(uint id) {
            string name;
            using(var candidate=Acquire(id,session,out name)) {
                return candidate!=null && IsRuntime(name,image) ? candidate.born : -1;
            }
        }
        void Clear() {
            foreach(var lease in cache.Values)lease.Dispose();
            cache.Clear();
        }
        internal bool Owns(uint pid) {
            if(!browser.Alive || pid==0)return false;
            if(pid==root)return true;
            ProcessLease lease;
            if(cache.TryGetValue(pid,out lease)) {
                if(lease.Alive)return lease.included;
                lease.Dispose();
                cache.Remove(pid);
            }
            string name;
            lease=Acquire(pid,session,out name);
            if(lease==null)return false;
            if(cache.Count>=64)Clear();
            cache.Add(pid,lease);
            if(String.Equals(name,KeyImage,StringComparison.OrdinalIgnoreCase))
                lease.keys=SameParent(pid,GetCurrentProcessId(),Parents());
            lease.included=IsRuntime(name,image) && lease.born>=browser.born &&
                Related(root,browser.born,pid,lease.born,Parents(),ParentBorn);
            return lease.included && lease.Alive && browser.Alive;
        }
        public void Dispose() { Clear();browser.Dispose(); }
    }

    static void Release(object v) { if(v!=null)Marshal.ReleaseComObject(v); }
    static bool IsTarget(IControl c,ref bool shared,BrowserTree browser,bool dockPlayback,out bool foreign) {
        foreign=true;
        int state;
        c.GetState(out state);
        if(state==0 || state==2){foreign=false;return false;}
        if(state!=1)throw new InvalidOperationException();
        var info=(IControl2)c;
        int system=info.IsSystemSoundsSession();
        if(system==0)return false;
        if(system!=1)throw new COMException("",system);
        uint pid;
        int result=info.GetProcessId(out pid);
        if(result==MultipleOwners) {shared=true;return false;}
        if(result!=0 || pid==0)throw new COMException("",result);
        foreign=!browser.Owns(pid);
        // An optional key session plays only digital zeroes. Never use it
        // as evidence of a Dot reply, and never exempt any microphone.
        if(foreign && dockPlayback && browser.IsKeySibling(pid)){foreign=false;return false;}
        return !foreign;
    }
    static bool Match(string label,bool capture) {
        return DockTarget.Matches(label,Dock,capture);
    }
    static string EndpointLabel(IDevice d) {
        IProperties props;
        d.OpenPropertyStore(0,out props);
        try {
            var k=new Key{fmtid=new Guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"),pid=14};
            Value v;
            props.GetValue(ref k,out v);
            try {
                if(v.type!=31 || v.text==IntPtr.Zero)throw new InvalidOperationException();
                return Marshal.PtrToStringUni(v.text);
            } finally { PropVariantClear(ref v); }
        } finally { Release(props); }
    }
    static bool IsDock(IDevice d,bool capture) {
        if(!Match(EndpointLabel(d),capture))return false;
        IProperties props;
        d.OpenPropertyStore(0,out props);
        try {
            var k=new Key{fmtid=new Guid("8C7ED206-3F8A-4827-B3AB-AE9E1FAEFC6C"),pid=2};
            Value v;
            props.GetValue(ref k,out v);
            try { DockTarget.Check(v.type,v.text); }
            finally { PropVariantClear(ref v); }
        } finally { Release(props); }
        return true;
    }
    sealed class Reading : IDisposable {
        readonly BrowserTree browser;
        public Reading(BrowserTree owner) {browser=owner;}
        public bool foreignRender,foreignCapture,unlocked;
        public int dockDefaults,unresolvedRoles;
        // Windows can drop a display endpoint before electing another default.
        // Role lookups only drive a notice. CheckFlow independently verifies
        // the selected physical endpoints and every active session.
        void Defaults(IDevices devices) {
            stage="playback_roles";
            for(int role=0;role<3;role++){
                IDevice d=null;
                try{
                    devices.GetDefaultAudioEndpoint(0,role,out d);
                    if(d==null){unresolvedRoles|=1<<role;continue;}
                    string label=EndpointLabel(d);
                    if(String.IsNullOrEmpty(label))unresolvedRoles|=1<<role;
                    else if(Match(label,false))dockDefaults|=1<<role;
                }catch(COMException){unresolvedRoles|=1<<role;}
                catch(InvalidOperationException){unresolvedRoles|=1<<role;}
                catch(UnauthorizedAccessException){unresolvedRoles|=1<<role;}
                finally{Release(d);}
            }
        }
        public bool mic,speaker,audible,elseMic,elseSpeaker,shared;
        public bool nonzero,zeroBoundary;
        public int mics,speakers;
        public string error;
        string stage;
        readonly List<IControl> meters=new List<IControl>();
        void Failed(Exception e) {
            if(error==null)error=stage+"_"+e.HResult.ToString("X8");
        }
        void CheckFlow(IDevices devices,bool capture) {
            ICollection endpoints=null;
            try {
                stage="endpoints";
                devices.EnumAudioEndpoints(capture?1:0,1,out endpoints);
                uint count;
                endpoints.GetCount(out count);
                for(uint i=0;i<count;i++) {
                    IDevice d=null;
                    object manager=null;
                    ISessions list=null;
                    try {
                        stage="device";
                        endpoints.Item(i,out d);
                        stage="label";
                        bool dock=IsDock(d,capture);
                        if(dock) { if(capture)mics++; else speakers++; }
                        stage="manager";
                        Guid iid=typeof(IManager2).GUID;
                        d.Activate(ref iid,23,IntPtr.Zero,out manager);
                        stage="sessions";
                        ((IManager2)manager).GetSessionEnumerator(out list);
                        int total;
                        list.GetCount(out total);
                        if(total<0)throw new InvalidOperationException();
                        for(int j=0;j<total;j++) {
                            IControl c=null;
                            try {
                                stage="session";
                                list.GetSession(j,out c);
                                stage="owner";
                                bool foreign;
                                if(!IsTarget(c,ref shared,browser,dock && !capture,out foreign)){
                                    // A recorder on a separate input can coexist with this dock.
                                    // Still check the target's own sessions on every endpoint below.
                                    if(dock && capture && foreign)foreignCapture=true;
                                    if(dock && !capture && foreign)foreignRender=true;
                                    continue;
                                }
                                if(capture) { if(dock)mic=true; else elseMic=true; }
                                else if(!dock)elseSpeaker=true;
                                else {
                                    speaker=true;
                                    meters.Add(c);
                                    c=null;
                                }
                            } catch(Exception e) { if(capture)foreignCapture=true; Failed(e); }
                            finally { Release(c); }
                        }
                    } catch(Exception e) { if(capture)foreignCapture=true; Failed(e); }
                    finally { Release(list); Release(manager); Release(d); }
                }
            } finally { Release(endpoints); }
        }
        public void Scan() {
            IDevices devices=null;
            try {
                stage="session_lock";
                unlocked=Unlocked();
                stage="enumerator";
                devices=(IDevices)new Enumerator();
                Defaults(devices);
                CheckFlow(devices,true);
                CheckFlow(devices,false);
            } catch(Exception e) { Failed(e); }
            finally { Release(devices); }
        }
        public void CheckPeak() {
            if(audible || error!=null)return;
            stage="meter";
            try {
                foreach(var c in meters) {
                    float peak;
                    int rc=((IMeter)c).GetPeakValue(out peak);
                    if(rc!=0)throw new COMException("",rc);
                    if(!(peak>=0 && peak<=1))throw new InvalidOperationException();
                    if(peak>0)nonzero=true;
                    // Ignore low-level comfort noise from an open WebRTC stream.
                    if(SpeechLevel(peak)) { audible=true; return; }
                }
            } catch(Exception e) { Failed(e); }
        }
        static string Bit(bool b) {return b?"true":"false";}
        public string Json() {
            return "{\"ok\":"+Bit(error==null)+",\"dock_capture\":"+Bit(mic)+",\"dock_render\":"+Bit(speaker)
                +",\"dock_audible\":"+Bit(audible)+",\"other_capture\":"+Bit(elseMic)+",\"other_render\":"+Bit(elseSpeaker)
                +",\"foreign_render\":"+Bit(foreignRender)+",\"foreign_capture\":"+Bit(foreignCapture)+",\"unlocked\":"+Bit(unlocked)
                +",\"dock_zero\":"+Bit(zeroBoundary && speaker && !audible && !nonzero && error==null && !shared)
                +",\"dock_roles\":"+dockDefaults+",\"unresolved_roles\":"+unresolvedRoles
                +",\"diagnostic\":"+(shared?"\"shared_session_excluded\"":"null")
                +",\"dock_mics\":"+mics+",\"dock_speakers\":"+speakers+",\"error\":"+(error==null?"null":"\""+error+"\"")+"}";
        }
        public void Dispose() {foreach(var c in meters)Release(c);}
    }
    static bool SpeechLevel(float peak) {return peak>=0.006f;}
    static bool Options(string[] args,out uint browserPid) {
        browserPid=0;
        return args.Length==2 && args[0]=="--watch" &&
            uint.TryParse(args[1],System.Globalization.NumberStyles.None,
                          System.Globalization.CultureInfo.InvariantCulture,out browserPid) && browserPid!=0;
    }

    static bool Test() {
        // No COM activation, process lookup, device enumeration or recording.
        if(IntPtr.Size!=8 || Marshal.SizeOf(typeof(ProcessEntry))!=568)return false;
        if(SpeechLevel(0.001f) || !SpeechLevel(0.05f))return false;
        uint id;
        if(Options(new string[0],out id) || Options(new[]{"--watch"},out id) ||
           !Options(new[]{"--watch","123"},out id) || id!=123 ||
           Options(new[]{"--watch","0"},out id) || Options(new[]{"--watch","-1"},out id) ||
           Options(new[]{"--watch","123","4"},out id) || Options(new[]{"--routes","123"},out id))return false;
        if(!ActiveSession(7,1,7,0,1) || ActiveSession(7,1,7,0,0) ||
           ActiveSession(7,1,8,0,1) || ActiveSession(7,1,7,4,1))return false;
        var parents=new Dictionary<uint,uint>{{4,20},{5,20},{6,21},{7,0}};
        if(!BrowserTree.SameParent(4,5,parents) || BrowserTree.SameParent(4,6,parents) ||
           BrowserTree.SameParent(4,4,parents) || BrowserTree.SameParent(7,2,parents))return false;
        const string image=@"C:\Runtime\msedgewebview2.exe";
        if(!BrowserTree.IsRuntime(image,null) || !BrowserTree.IsRuntime(image,image.ToUpperInvariant()) ||
           BrowserTree.IsRuntime(@"C:\Other\msedgewebview2.exe",image) ||
           BrowserTree.IsRuntime("msedgewebview2.exe",null) ||
           BrowserTree.IsRuntime(@"C:\Runtime\msedge.exe",null))return false;
        var map=new Dictionary<uint,uint>{{2,1},{3,2},{4,5},{5,4},{6,9},{7,7},{9,0}};
        Func<uint,long> born=delegate(uint pid){return 20;};
        if(!BrowserTree.Related(1,10,1,10,map,born) ||
           !BrowserTree.Related(1,10,2,10,map,born) ||
           !BrowserTree.Related(1,10,3,30,map,born) ||
           BrowserTree.Related(1,10,3,15,map,born) || // parent younger than child
           BrowserTree.Related(1,10,2,8,map,born) || // recycled root
           BrowserTree.Related(1,10,3,30,map,delegate(uint p){return -1;}) ||
           BrowserTree.Related(1,10,4,30,map,born) ||
           BrowserTree.Related(1,10,6,30,map,born) ||
           BrowserTree.Related(1,10,7,30,map,born) ||
           BrowserTree.Related(1,10,8,30,map,born))return false;
        using(var sample=new Reading(null){mic=true,foreignCapture=true,unlocked=false}) {
            var json=sample.Json();
            if(!json.Contains("\"dock_capture\":true") || !json.Contains("\"foreign_capture\":true") ||
               !json.Contains("\"unlocked\":false"))return false;
        }
        using(var sample=new Reading(null){speaker=true,zeroBoundary=true}) {
            if(!sample.Json().Contains("\"dock_zero\":true"))return false;
            sample.nonzero=true;
            if(!sample.Json().Contains("\"dock_zero\":false"))return false;
        }
        return DockTarget.TestLabels();
    }
    static bool Send(string json) {
        if(!Console.IsOutputRedirected) { Console.WriteLine(json); return true; }
        // Framework Console.WriteLine can suppress broken pipe errors. Stop
        // the watch promptly if the consuming process closes its read end.
        byte[] bytes=Encoding.ASCII.GetBytes(json+"\n");
        int sent;
        return WriteFile(GetStdHandle(-11),bytes,bytes.Length,out sent,IntPtr.Zero) && sent==bytes.Length;
    }
    [MTAThread] static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--self-test") {
            bool ok=Test(); Console.WriteLine(ok?"OK":"FAILED"); return ok?0:1;
        }
        uint id;
        if(!DockTarget.Valid || !Options(args,out id))return 2;
        using(var browser=BrowserTree.Open(id)) {
            if(browser==null)return 3;
            return Monitor(browser);
        }
    }
    // The parent always starts the packaged meter with a private stdin pipe.
    // EOF cancels the timer even if the WebView browser process remains alive.
    // Any byte also cancels. No interactive input or child commands are used.
    internal static ManualResetEvent ParentStopSignal() {
        var stop=new ManualResetEvent(false);
        if(Console.IsInputRedirected){
            var thread=new Thread(new ThreadStart(delegate{
                try{Console.OpenStandardInput().ReadByte();}
                catch(IOException){}catch(InvalidOperationException){}
                finally{stop.Set();}
            }));
            thread.IsBackground=true;
            thread.Start();
        }
        return stop;
    }
    static int Monitor(BrowserTree browser) {
        var stop=ParentStopSignal();
        var clock=Stopwatch.StartNew();
        long next=0;
        bool previousPeak=false,previousZero=false,sawCapture=false;
        long tailUntil=0;
        try {
            do {
                using(var r=new Reading(browser)) {
                    r.Scan();
                    r.CheckPeak();
                    // Report fresh routes at the boundary. A previous peak is
                    // valid for this interval only if this browser still renders here.
                    bool atBoundary=r.audible;
                    // A silent lingering browser session is not the same as no
                    // renderer. Admit only complete zero intervals, never low audio.
                    r.zeroBoundary=previousZero && clock.ElapsedMilliseconds<=next+95;
                    r.audible|=r.error==null && r.speaker && previousPeak;
                    if(stop.WaitOne(0) || !browser.Alive || !Send(r.Json()))return 0;
                    r.audible=atBoundary;
                    if(next==0 || clock.ElapsedMilliseconds>=next+250)next=clock.ElapsedMilliseconds;
                    // Short sampling burst only on a capture -> idle edge.
                    // No microphone reads. Normal calls keep a 4 Hz cadence.
                    // A silent renderer can linger for several seconds after the
                    // input releases. Keep checking until the page can park it.
                    if(sawCapture && !r.mic)tailUntil=clock.ElapsedMilliseconds+4600;
                    sawCapture=r.mic;
                    next+=!r.mic && clock.ElapsedMilliseconds<tailUntil?60:250;
                    // Sample only a known dock render session between reports
                    // to avoid missing short speech. Keep only the boolean.
                    while(clock.ElapsedMilliseconds<next) {
                        long remain=next-clock.ElapsedMilliseconds;
                        if(remain<=0)break;
                        bool needPeak=r.error==null && r.speaker && !r.audible;
                        if(stop.WaitOne((int)Math.Min(needPeak?16:250,remain)))return 0;
                        if(needPeak)r.CheckPeak();
                    }
                    previousPeak=r.error==null && r.audible;
                    previousZero=r.error==null && r.speaker && !r.audible && !r.nonzero && !r.shared;
                }
            } while(!stop.WaitOne(0) && browser.Alive);
        } catch(IOException) { return 0; } // parent closed its read pipe
        return 0;
    }
}
