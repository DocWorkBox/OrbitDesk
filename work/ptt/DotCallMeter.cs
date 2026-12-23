// x64, MTA. Only endpoint/session metadata and a zero/nonzero indication
// from Codex's dock render sessions. No capture meter or audio clients.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

internal static partial class DotCallMeter {
    static readonly string Dock = DockTarget.Label;
    const string PackageFamily = "OpenAI.Codex_2p2nqsd0c76g0";
    const int MultipleOwners = 0x0889000D; // AUDCLNT_S_NO_SINGLE_PROCESS

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Enumerator {}
    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevices {
        void EnumAudioEndpoints(int flow,uint states,out ICollection result);
        void GetDefaultAudioEndpoint(int flow,int role,out IDevice endpoint);
        void GetDevice(IntPtr id,out IDevice endpoint);
        void RegisterEndpointNotificationCallback([MarshalAs(UnmanagedType.Interface)] IArrivalClient callback);
        void UnregisterEndpointNotificationCallback([MarshalAs(UnmanagedType.Interface)] IArrivalClient callback);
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
    [DllImport("kernel32.dll",ExactSpelling=true,CharSet=CharSet.Unicode)]
    static extern int GetPackageFamilyName(IntPtr process,ref uint length,StringBuilder result);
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

    // Keep the original process handle alive for the whole watch. Even if
    // its PID is recycled, a signalled handle can never grant an exemption.
    sealed class WakeOwner : IDisposable {
        internal static readonly string Image=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"DockWakeInput.exe");
        readonly uint pid;
        readonly IntPtr handle;
        WakeOwner(uint id,IntPtr process) { pid=id;handle=process; }
        internal static bool Trusted(string image,uint ownSession,uint targetSession) {
            return ownSession!=0 && targetSession==ownSession &&
                String.Equals(image,Image,StringComparison.OrdinalIgnoreCase);
        }
        internal static WakeOwner Open(uint id) {
            IntPtr h=OpenProcess(0x101000,false,id); // SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
            if(h==IntPtr.Zero)return null;
            try {
                uint ownSession,targetSession;
                var image=new StringBuilder(32768);
                uint size=(uint)image.Capacity;
                if(!ProcessIdToSessionId(GetCurrentProcessId(),out ownSession) ||
                   !ProcessIdToSessionId(id,out targetSession) ||
                   !QueryFullProcessImageNameW(h,0,image,ref size) ||
                   !Trusted(image.ToString(),ownSession,targetSession) ||
                   WaitForSingleObject(h,0)!=258)return null; // WAIT_TIMEOUT means still running.
                var owner=new WakeOwner(id,h);
                h=IntPtr.Zero;
                return owner;
            } finally { if(h!=IntPtr.Zero)CloseHandle(h); }
        }
        internal static bool Matches(uint id,uint actual,int result,uint wait) {
            return id!=0 && id==actual && result==0 && wait==258;
        }
        internal bool Owns(uint actual,int result) {
            return Matches(pid,actual,result,WaitForSingleObject(handle,0));
        }
        public void Dispose() { CloseHandle(handle); }
    }

    static void Release(object v) { if(v!=null)Marshal.ReleaseComObject(v); }
    static bool Family(string family) {
        return String.Equals(family,PackageFamily,StringComparison.OrdinalIgnoreCase);
    }
    static bool IsCodex(IControl c,ref bool shared,WakeOwner wake,out bool foreign) {
        // Only an active, single-process, attributed stream can clear the
        // conservative default. System capture is foreign too.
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
        // A shared session's creator is insufficient to attribute the meter.
        // Exclude it even when the creator belongs to the target package.
        if(result==MultipleOwners)shared=true;
        if((result!=0 && result!=MultipleOwners) || pid==0)throw new COMException("",result);
        if(wake!=null && wake.Owns(pid,result)){foreign=false;return false;}
        IntPtr handle=OpenProcess(0x1000,false,pid);
        if(handle==IntPtr.Zero)throw new COMException("",Marshal.GetHRForLastWin32Error());
        try {
            var family=new StringBuilder(256);
            uint n=(uint)family.Capacity;
            int rc=GetPackageFamilyName(handle,ref n,family);
            if(rc==15700)return false; // APPMODEL_ERROR_NO_PACKAGE
            if(rc!=0)throw new COMException("",rc);
            bool codex=Family(family.ToString());
            if(result!=0 && codex)throw new COMException("",result);
            foreign=!codex;
            return codex;
        } finally { CloseHandle(handle); }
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
        readonly WakeOwner wake;
        public Reading(WakeOwner owner) {wake=owner;}
        public bool foreignRender,foreignCapture,unlocked;
        public int dockDefaults,unresolvedRoles;
        static bool Foreign(IControl c) {
            int state;c.GetState(out state);
            if(state!=1)return false;
            var info=(IControl2)c;
            if(info.IsSystemSoundsSession()==0)return true;
            uint pid;int hr=info.GetProcessId(out pid);
            if((hr!=0 && hr!=MultipleOwners) || pid==0)return true;
            // The companion's media-key lease plays silence only. A random
            // process with the same base name is not enough to exempt it.
            try {
                using(var proc=Process.GetProcessById((int)pid)) {
                    return !String.Equals(proc.MainModule.FileName,
                        Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"DockKeys.exe"),
                        StringComparison.OrdinalIgnoreCase);
                }
            } catch {return true;}
        }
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
        public int mics,speakers;
        public string error;
        string stage;
        // A protected session can deny its owner lookup after its endpoint
        // has already been counted. Never turn such a reading into a permit.
        bool enumerationFinished,otherFailure;
        bool PortsVerified {
            get { return enumerationFinished && !otherFailure && error=="owner_80070005"; }
        }
        readonly List<IControl> meters=new List<IControl>();
        void Failed(Exception e) {
            if(stage!="owner" || e.HResult!=unchecked((int)0x80070005))otherFailure=true;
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
                                if(!IsCodex(c,ref shared,capture && dock?wake:null,out foreign)){
                                    // A recorder on a separate input can coexist with this dock.
                                    // Still check the target's own sessions on every endpoint below.
                                    if(dock && capture && foreign)foreignCapture=true;
                                    if(dock && !capture && Foreign(c))foreignRender=true;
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
                enumerationFinished=true;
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
                +",\"dock_roles\":"+dockDefaults+",\"unresolved_roles\":"+unresolvedRoles
                +",\"ports_verified\":"+Bit(PortsVerified)
                +",\"diagnostic\":"+(shared?"\"shared_session_excluded\"":"null")
                +",\"dock_mics\":"+mics+",\"dock_speakers\":"+speakers+",\"error\":"+(error==null?"null":"\""+error+"\"")+"}";
        }
        internal static bool TestDeniedOwner(){
            using(var sample=new Reading(null){stage="owner",mics=1,speakers=1,dockDefaults=7}){
                var denied=new COMException("",unchecked((int)0x80070005));
                sample.Failed(denied);
                if(sample.PortsVerified)return false;
                sample.enumerationFinished=true;
                sample.Failed(denied);
                var json=sample.Json();
                if(!sample.PortsVerified || !json.Contains("\"ports_verified\":true") ||
                   !json.Contains("\"ok\":false") || !json.Contains("\"dock_roles\":7"))return false;
                sample.stage="label";
                sample.Failed(denied);
                if(sample.PortsVerified)return false;
            }
            using(var sample=new Reading(null){stage="owner",enumerationFinished=true}){
                sample.Failed(new COMException("",unchecked((int)0x80004005)));
                return !sample.PortsVerified;
            }
        }
        public void Dispose() {foreach(var c in meters)Release(c);}
    }
    static bool SpeechLevel(float peak) {return peak>=0.006f;}
    static bool Options(string[] args,out bool watch,out uint wakePid) {
        watch=args.Length!=0 && args[0]=="--watch";
        wakePid=0;
        if(args.Length==0 || (watch && args.Length==1))return true;
        return watch && args.Length==3 && args[1]=="--wake-pid" &&
            uint.TryParse(args[2],System.Globalization.NumberStyles.None,
                          System.Globalization.CultureInfo.InvariantCulture,out wakePid) && wakePid!=0;
    }
    static bool Test() {
        if(!Reading.TestDeniedOwner() || SpeechLevel(0.001f) || !SpeechLevel(0.05f))return false;
        bool watch; uint id;
        if(!Options(new string[0],out watch,out id) || watch || id!=0 ||
           !Options(new[]{"--watch"},out watch,out id) || !watch || id!=0 ||
           !Options(new[]{"--watch","--wake-pid","123"},out watch,out id) || !watch || id!=123 ||
           Options(new[]{"--watch","--wake-pid","0"},out watch,out id) ||
           Options(new[]{"--watch","--wake-pid","-1"},out watch,out id) ||
           Options(new[]{"--watch","--wake-pid"},out watch,out id))return false;
        if(!ActiveSession(7,1,7,0,1) || ActiveSession(7,1,7,0,0) || ActiveSession(7,1,7,0,-1) ||
           ActiveSession(7,1,8,0,1) || ActiveSession(7,1,7,4,1) ||
           !WakeOwner.Trusted(WakeOwner.Image,7,7) || WakeOwner.Trusted(WakeOwner.Image,7,9) ||
           WakeOwner.Trusted("DockWakeInput.exe",7,7) || WakeOwner.Trusted(WakeOwner.Image+".bak",7,7) ||
           !WakeOwner.Matches(17,17,0,258) || WakeOwner.Matches(17,17,MultipleOwners,258) ||
           WakeOwner.Matches(17,18,0,258) || WakeOwner.Matches(17,17,0,0) ||
           WakeOwner.Matches(17,17,0,uint.MaxValue))return false;
        using(var sample=new Reading(null){mic=true,foreignCapture=true,unlocked=false}) {
            var json=sample.Json();
            if(!json.Contains("\"dock_capture\":true") || !json.Contains("\"foreign_capture\":true") ||
               !json.Contains("\"unlocked\":false"))return false;
        }
        return Family("OpenAI.Codex_2p2nqsd0c76g0") && !Family("OpenAI.Codex_") && !Family("OpenAI.Codex_other")
            && !Family("OpenAI.ChatGPT_2p2nqsd0c76g0") && !Family("Codex")
            && DockTarget.TestLabels();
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
        bool watch; uint id;
        if(args.Length==1 && args[0]=="--await-dock")return AwaitDock();
        if(!DockTarget.Valid || !Options(args,out watch,out id))return 2;
        using(var wake=id!=0?WakeOwner.Open(id):null) {
            if(id!=0 && wake==null)return 3;
            return Monitor(watch,wake);
        }
    }
    static int Monitor(bool watch,WakeOwner wake) {
        var clock=Stopwatch.StartNew();
        long next=0;
        bool previousPeak=false;
        try {
            do {
                using(var r=new Reading(wake)) {
                    r.Scan();
                    r.CheckPeak();
                    // Report fresh routes at the boundary. A previous peak is
                    // valid for this interval only if Codex still renders here.
                    bool atBoundary=r.audible;
                    r.audible|=r.error==null && r.speaker && previousPeak;
                    if(!Send(r.Json()))return 0;
                    if(!watch)return r.error==null?0:3;
                    r.audible=atBoundary;
                    if(next==0 || clock.ElapsedMilliseconds>=next+250)next=clock.ElapsedMilliseconds;
                    // Get two independently checked input ownership samples
                    // promptly during warm-up, then return to 4 Hz.
                    next+=wake!=null && clock.ElapsedMilliseconds<450?60:250;
                    // Sample only a known dock render session between reports
                    // to avoid missing short speech. Keep only the boolean.
                    while(clock.ElapsedMilliseconds<next) {
                        long remain=next-clock.ElapsedMilliseconds;
                        if(remain<=0)break;
                        bool needPeak=r.error==null && r.speaker && !r.audible;
                        Thread.Sleep((int)Math.Min(needPeak?16:250,remain));
                        if(needPeak)r.CheckPeak();
                    }
                    previousPeak=r.error==null && r.audible;
                }
            } while(watch);
        } catch(IOException) { return 0; } // parent closed its read pipe
        return 0;
    }
}
