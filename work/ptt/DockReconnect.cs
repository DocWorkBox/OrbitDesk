// Windows x64. Only the selected paired Bluetooth speaker may receive one
// KSPROPERTY_ONESHOT_RECONNECT. No audio clients, pairing or policy changes.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Windows.Devices.Bluetooth;
using Windows.Devices.Enumeration;

internal static class DockReconnect {
    static string Dock=DockTarget.Label;
    const int Missing=unchecked((int)0x80070490);
    static string stage="init";
    static bool sent;
    [ComImport,Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Enumerator {}
    [ComImport,Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevices {
        void EnumAudioEndpoints(int flow,uint states,out ICollection result);
        [PreserveSig] int GetDefaultAudioEndpoint(int flow,int role,out IDevice endpoint);
        void GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id,out IDevice device);
    }
    [ComImport,Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICollection {
        void GetCount(out uint n); void Item(uint i,out IDevice endpoint);
    }
    [ComImport,Guid("D666063F-1587-4E43-81F1-B948E807363F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevice {
        void Activate(ref Guid iid,uint context,IntPtr args,[MarshalAs(UnmanagedType.IUnknown)] out object value);
        void OpenPropertyStore(uint mode,out IProperties store);
        void GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
        void GetState(out uint state);
    }
    [StructLayout(LayoutKind.Sequential)] struct Key {public Guid group;public uint id;}
    [StructLayout(LayoutKind.Explicit,Size=24)] struct Value {
        [FieldOffset(0)] public ushort type;
        [FieldOffset(8)] public IntPtr ptr;
    }
    [ComImport,Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IProperties {
        void GetCount(out uint count); void GetAt(uint index,out Key key);
        void GetValue(ref Key key,out Value value);
    }
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref Value v);
    [ComImport,Guid("2A07407E-6497-4A18-9787-32F79BD0D98F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ITopology {
        void GetConnectorCount(out uint count);
        void GetConnector(uint index,out IConnector connector);
    }
    [ComImport,Guid("9C2C4058-23F5-41DE-877A-DF3AF236A09E"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IConnector {
        void Slot1();void Slot2();void Slot3();void Slot4();void Slot5();void Slot6();void Slot7();
        void GetDeviceIdConnectedTo([MarshalAs(UnmanagedType.LPWStr)] out string id);
    }
    [StructLayout(LayoutKind.Sequential)]
    struct Property {public Guid set;public uint id,flags;}
    [ComImport,Guid("28F54685-06FD-11D2-B27A-00A0C9223196"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IKsControl {
        [PreserveSig] int KsProperty(ref Property request,uint size,IntPtr data,uint length,out uint returned);
    }
    static void Release(object o) { if(o!=null)Marshal.ReleaseComObject(o); }
    static void Report(string line) { Console.WriteLine(line);Console.Out.Flush(); }
    static void Require(bool check,string reason) { if(!check){stage=reason;throw new InvalidOperationException();} }
    static string KeyValue(IDevice device,bool container,bool instance=false) {
        IProperties store;
        device.OpenPropertyStore(0,out store);
        try {
            Key key=container ? new Key{group=new Guid("8C7ED206-3F8A-4827-B3AB-AE9E1FAEFC6C"),id=2}
                : new Key{group=new Guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"),id=14};
            if(instance)key=new Key{ group=new Guid("78C34FC8-104A-4ACA-9EA4-524D52996E57"),id=256 };
            Value value;
            store.GetValue(ref key,out value);
            try {
                if(value.ptr==IntPtr.Zero)return "";
                if(value.type==31)return Marshal.PtrToStringUni(value.ptr);
                if(container && value.type==72)return ((Guid)Marshal.PtrToStructure(value.ptr,typeof(Guid))).ToString();
                return "";
            } finally { PropVariantClear(ref value); }
        } finally {Release(store);}
    }
    static bool Label(string label,bool capture) {
        return DockTarget.Matches(label,Dock,capture);
    }
    sealed class Pair { public Guid container; public bool connected; public string suffix; }
    static Pair[] Pairs() {
        stage="paired";
        string selector=BluetoothDevice.GetDeviceSelectorFromPairingState(true);
        string[] names={"System.Devices.Aep.ContainerId","System.Devices.ContainerId","System.Devices.Aep.IsConnected"};
        var task=DeviceInformation.FindAllAsync(selector,names,DeviceInformationKind.AssociationEndpoint).AsTask();
        Require(task.Wait(5000),"paired_timeout");
        var found=new List<Pair>();
        foreach(var device in task.Result) {
            string suffix=DockTarget.Extract(device.Name);
            if(suffix==null || !device.Pairing.IsPaired)continue;
            Guid container=Guid.Empty;
            object v;
            var props=device.Properties;
            foreach(string name in names.Take(2)) {
                if(props.TryGetValue(name,out v) && v!=null && Guid.TryParse(v.ToString(),out container) && container!=Guid.Empty)break;
            }
            bool connected=props.TryGetValue(names[2],out v) && v is bool && (bool)v;
            found.Add(new Pair{container=container,connected=connected,suffix=suffix});
        }
        Require(found.Count<=32,"count");
        return found.ToArray();
    }
    static Pair Paired() {
        Require(DockTarget.Valid,"no_selection");
        var paired=Pairs().Where(p=>p.suffix==DockTarget.Suffix).ToArray();
        Require(paired.Length==1,paired.Length==0?"no_pair":"ambiguous_pair");
        Require(DockTarget.Same(paired[0].container),"pair_container");
        return paired[0];
    }
    static int Inventory(IDevices devices) {
        foreach(Pair pair in Pairs().OrderBy(p=>p.suffix,StringComparer.Ordinal)) {
            Dock=DockTarget.Prefix+pair.suffix;
            string state="incomplete";
            string pin=new string('0',32);
            if(pair.container!=Guid.Empty) {
                pin=DockTarget.Stamp(pair.container);
                try{
                    var speaker=Find(devices,false,pair.container);
                    var mic=Find(devices,true,pair.container);
                    state=(speaker.state==1 && mic.state==1)?"online":"offline";
                }catch(InvalidOperationException){}catch(COMException){}
            }
            Report("PAIR "+pair.suffix+" "+pin+" "+state);
        }
        return 0;
    }
    sealed class Endpoint {
        public string id; public uint state;
        public string Status { get {return state==1?"active":state==8?"unplugged":"unavailable";} }
    }
    static Endpoint Find(IDevices devices,bool capture,Guid container) {
        stage=capture?"input":"output";
        ICollection all=null;
        Endpoint found=null;
        try {
            devices.EnumAudioEndpoints(capture?1:0,1|8,out all);
            uint count;
            all.GetCount(out count);
            for(uint i=0;i<count;i++) {
                IDevice d=null;
                try {
                    all.Item(i,out d);
                    if(!Label(KeyValue(d,false),capture))continue;
                    Require(found==null,"ambiguous_"+stage);
                    Guid g;
                    Require(Guid.TryParse(KeyValue(d,true),out g) && g==container,"container_"+stage);
                    found=new Endpoint();
                    d.GetId(out found.id);
                    d.GetState(out found.state);
                } finally {Release(d);}
            }
            Require(found!=null,"missing_"+stage);
            return found;
        } finally {Release(all);}
    }
    static string Filter(IDevices devices,Endpoint speaker) {
        stage="topology";
        IDevice d=null;
        object topology=null;
        IConnector connector=null;
        try {
            devices.GetDevice(speaker.id,out d);
            Guid iid=typeof(ITopology).GUID;
            d.Activate(ref iid,23,IntPtr.Zero,out topology);
            uint count;
            ((ITopology)topology).GetConnectorCount(out count);
            Require(count==1,"connector_count");
            ((ITopology)topology).GetConnector(0,out connector);
            string id;
            connector.GetDeviceIdConnectedTo(out id);
            IDevice adapter=null;
            try {
                devices.GetDevice(id,out adapter);
                string instance=KeyValue(adapter,false,true);
                Require(instance.StartsWith(@"BTHENUM\",StringComparison.OrdinalIgnoreCase)
                     || instance.StartsWith(@"BTHHFENUM\",StringComparison.OrdinalIgnoreCase),"not_bluetooth");
            } finally { Release(adapter); }
            return id;
        } finally {Release(connector);Release(topology);Release(d);}
    }
    static string[] Defaults(IDevices devices) {
        var result=new string[6];
        for(int i=0;i<6;i++) {
            IDevice d=null;
            try {
                int hr=devices.GetDefaultAudioEndpoint(i/3,i%3,out d);
                if(hr==Missing)continue;
                Marshal.ThrowExceptionForHR(hr);
                d.GetId(out result[i]);
            } finally { Release(d); }
        }
        return result;
    }
    static int Changed(string[] before,string[] now) {
        int mask=0;
        for(int i=0;i<6;i++)if(!String.Equals(before[i],now[i],StringComparison.OrdinalIgnoreCase))mask|=1<<i;
        return mask;
    }
    static int Request(IDevices devices,string filter) {
        stage="ks_open";
        IDevice adapter=null;
        object control=null;
        try {
            devices.GetDevice(filter,out adapter);
            Guid iid=typeof(IKsControl).GUID;
            adapter.Activate(ref iid,23,IntPtr.Zero,out control);
            // KSPROPSETID_BtAudio, KSPROPERTY_ONESHOT_RECONNECT, KSPROPERTY_TYPE_GET.
            var k=new Property{set=new Guid("7FA06C40-B8F6-4C7E-8556-E8C33A12E54D"),id=0,flags=1};
            uint returned;
            stage="request";
            sent=true;
            return ((IKsControl)control).KsProperty(ref k,(uint)Marshal.SizeOf(typeof(Property)),IntPtr.Zero,0,out returned);
        } finally {Release(control);Release(adapter);}
    }
    static int Run(IDevices devices,bool connect) {
        Pair pair=Paired();
        Endpoint speaker=Find(devices,false,pair.container),mic=Find(devices,true,pair.container);
        stage="defaults";
        string[] before=Defaults(devices);
        Report("CHECK paired=yes bluetooth="+(pair.connected?"on":"off")+" output="+speaker.Status+" input="+mic.Status+
            " default_output_dock="+before.Take(3).Count(x=>x==speaker.id)+" default_input_dock="+before.Skip(3).Count(x=>x==mic.id));
        if(pair.connected || speaker.state==1 || mic.state==1) {Report("SKIP already_connected");return 0;}
        Require(speaker.state==8 && mic.state==8,"state");
        string filter=Filter(devices,speaker);
        Report("VERIFIED bluetooth_filter=yes container=match");
        if(!connect)return 0;
        Endpoint latest=Find(devices,false,pair.container);
        Require(latest.state==8 && latest.id==speaker.id && Filter(devices,latest)==filter,"changed");
        Require(Find(devices,true,pair.container).state==8 && Changed(before,Defaults(devices))==0,"changed");
        int hr=Request(devices,filter);
        Report("REQUEST hr="+hr.ToString("X8"));
        var timer=Stopwatch.StartNew();
        long ready=-1;
        int changes=0;
        do {
            stage="defaults";
            int observed=Changed(before,Defaults(devices));
            if((observed&~changes)!=0)Report("DEFAULT_CHANGED output_mask="+(observed&7)+" input_mask="+(observed>>3));
            changes|=observed;
            try {
                speaker=Find(devices,false,pair.container);
                mic=Find(devices,true,pair.container);
            } catch(COMException) {
                // The Bluetooth driver may replace an endpoint during startup.
                speaker=mic=new Endpoint();
            } catch(InvalidOperationException) {
                speaker=mic=new Endpoint();
            }
            if(speaker.state==1 && mic.state==1) {
                if(ready<0)ready=timer.ElapsedMilliseconds;
                if(timer.ElapsedMilliseconds-ready>=2000)break;
            } else ready=-1;
            Thread.Sleep(250);
        } while(timer.ElapsedMilliseconds<(hr<0?3000:15000));
        Report("RESULT output="+speaker.Status+" input="+mic.Status+" defaults_changed="+changes);
        return changes!=0 ? 5 : ready>=0 ? 0 : 4;
    }
    [MTAThread] static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--self-test")return DockTarget.Test()?0:2;
        if(args.Length!=1 || (args[0]!="--check" && args[0]!="--connect" && args[0]!="--list"))return 2;
        if(args[0]!="--list" && !DockTarget.Valid)return 2;
        IDevices devices=null;
        try {
            if(args[0]=="--list"){
                devices=(IDevices)new Enumerator();
                return Inventory(devices);
            }
            bool acquired;
            using(var mutex=new Mutex(true,@"Local\Orbit8352OneReconnect",out acquired)) {
                Require(acquired,"busy");
                devices=(IDevices)new Enumerator();
                return Run(devices,args[0]=="--connect");
            }
        } catch(Exception e) {
            Report("FAIL stage="+stage+" hr="+e.GetBaseException().HResult.ToString("X8")+" sent="+(sent?1:0));
            return 3;
        } finally {Release(devices);}
    }
}
