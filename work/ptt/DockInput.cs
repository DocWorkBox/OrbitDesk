// This process owns one explicit WASAPI capture stream, with no render or default path.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

internal static partial class DockInput {
    const int Rate=16000;
    static readonly string Dock=DockTarget.Label;
    static readonly Guid AudioClientId=typeof(IAudioClient).GUID;
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator {}
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("A95664D2-9614-4F35-A746-DE8DB63617E6")]
    interface IMMDeviceEnumerator {
        void EnumAudioEndpoints(int flow, uint state, out IMMDeviceCollection devices);
    }
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E")]
    interface IMMDeviceCollection {
        void GetCount(out uint count);
        void Item(uint index, out IMMDevice device);
    }
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("D666063F-1587-4E43-81F1-B948E807363F")]
    interface IMMDevice {
        void Activate(ref Guid iid, uint context, IntPtr parameters, [MarshalAs(UnmanagedType.IUnknown)] out object client);
        void OpenPropertyStore(uint mode, out IPropertyStore store);
        void GetId(out IntPtr id);
        void GetState(out uint state);
    }
    [StructLayout(LayoutKind.Sequential)] struct PropertyKey {public Guid fmtid; public uint pid;}
    [StructLayout(LayoutKind.Explicit, Size=24)] struct PropVariant {
        [FieldOffset(0)] public ushort vt;
        [FieldOffset(8)] public IntPtr str;
    }
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
    interface IPropertyStore {
        void GetCount(out uint count);
        void GetAt(uint index, out PropertyKey key);
        void GetValue(ref PropertyKey key, out PropVariant val);
    }
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref PropVariant value);

    static string Label(IMMDevice device) {
        IPropertyStore store;
        device.OpenPropertyStore(0, out store);
        try {
            var key = new PropertyKey {fmtid=new Guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"), pid=14};
            PropVariant pv;
            store.GetValue(ref key, out pv);
            try { return pv.vt==31 ? Marshal.PtrToStringUni(pv.str) : null; }
            finally { PropVariantClear(ref pv); }
        } finally { Marshal.ReleaseComObject(store); }
    }
    static bool MatchInput(string label,string target) {
        return DockTarget.Matches(label,target,true);
    }
    static void VerifyContainer(IMMDevice device) {
        IPropertyStore info;
        device.OpenPropertyStore(0,out info);
        try {
            var key=new PropertyKey{fmtid=new Guid("8C7ED206-3F8A-4827-B3AB-AE9E1FAEFC6C"),pid=2};
            PropVariant data;
            info.GetValue(ref key,out data);
            try { DockTarget.Check(data.vt,data.str); }
            finally { PropVariantClear(ref data); }
        } finally { Marshal.ReleaseComObject(info); }
    }

    static List<IMMDevice> FindInputs() {
        if(!DockTarget.Valid)throw new InvalidOperationException("CHOOSE_DOCK");
        var matches=new List<IMMDevice>();
        var en=(IMMDeviceEnumerator)new MMDeviceEnumerator();
        IMMDeviceCollection devices=null;
        try {
            // eCapture, DEVICE_STATE_ACTIVE. Fail on duplicate or changed identity.
            en.EnumAudioEndpoints(1,1u,out devices);
            uint count;
            devices.GetCount(out count);
            for(uint i=0;i<count;i++) {
                IMMDevice device=null;
                try {
                    devices.Item(i,out device);
                    if(!MatchInput(Label(device),Dock))continue;
                    VerifyContainer(device);
                    matches.Add(device);
                    device=null;
                } finally { if(device!=null)Marshal.ReleaseComObject(device); }
            }
            return matches;
        } catch {
            foreach(var match in matches)Marshal.ReleaseComObject(match);
            throw;
        } finally {
            if(devices!=null)Marshal.ReleaseComObject(devices);
            Marshal.ReleaseComObject(en);
        }
    }

    [StructLayout(LayoutKind.Sequential, Pack=2)]
    struct Wave {
        public ushort type, channels;
        public uint rate, byteRate;
        public ushort align, bits, extra;
    }
    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")]
    interface IAudioClient {
        void Initialize(int mode, uint flags, long duration, long periodicity, ref Wave format, IntPtr session);
        void GetBufferSize(out uint frames);
        void GetStreamLatency(out long latency);
        void GetCurrentPadding(out uint frames);
        void IsFormatSupported(int mode, IntPtr format, IntPtr closest);
        void GetMixFormat(out IntPtr format);
        void GetDevicePeriod(out long normal, out long min);
        void Start();
        void Stop();
        void Reset();
        void SetEventHandle(IntPtr evt);
        void GetService(ref Guid id, [MarshalAs(UnmanagedType.IUnknown)] out object obj);
    }
    [ComImport,InterfaceType(ComInterfaceType.InterfaceIsIUnknown),Guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317")]
    interface IInputFrames {
        void GetBuffer(out IntPtr data,out uint frames,out uint flags,IntPtr device,IntPtr clock);
        void ReleaseBuffer(uint frames);
        void GetNextPacketSize(out uint count);
    }
    static string IdOf(IMMDevice mic){
        IntPtr id;
        mic.GetId(out id);
        try{return Marshal.PtrToStringUni(id);}
        finally{Marshal.FreeCoTaskMem(id);}
    }
    static bool BoundInput(IMMDevice mic,string id) {
        uint state;
        mic.GetState(out state);
        return state==1 && !String.IsNullOrEmpty(id) && MatchInput(Label(mic),Dock) &&
            String.Equals(id,IdOf(mic),StringComparison.OrdinalIgnoreCase);
    }
    static bool IsCurrentInput(IMMDevice mic,string id) {
        if(!BoundInput(mic,id))return false;
        var inputs=FindInputs();
        try{return inputs.Count==1 && String.Equals(id,IdOf(inputs[0]),StringComparison.OrdinalIgnoreCase);}
        finally{foreach(var entry in inputs)Marshal.ReleaseComObject(entry);}
    }
}
