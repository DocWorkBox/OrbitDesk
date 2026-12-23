// Windows endpoint notifications are just a hint to repeat the full checks.
// No audio client, input stream, session meter, endpoint IDs or route changes.
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;

[StructLayout(LayoutKind.Sequential),ComVisible(true)]
public struct ArrivalKey { public Guid format; public uint id; }

[ComVisible(true),Guid("7991EEC9-7E89-4D85-8390-6C703CEC60C0"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IArrivalClient {
    [PreserveSig] int OnDeviceStateChanged(IntPtr ignored,uint state);
    [PreserveSig] int OnDeviceAdded(IntPtr ignored);
    [PreserveSig] int OnDeviceRemoved(IntPtr ignored);
    [PreserveSig] int OnDefaultDeviceChanged(int flow,int role,IntPtr ignored);
    [PreserveSig] int OnPropertyValueChanged(IntPtr ignored,ArrivalKey property);
}

[ComVisible(true),ClassInterface(ClassInterfaceType.None)]
public sealed class DockArrival : IArrivalClient,IDisposable {
    internal readonly AutoResetEvent Changed=new AutoResetEvent(false);
    internal volatile bool Done;
    // Callback threads only signal the observer. All COM work stays on Main.
    int Notify(){
        try{Changed.Set();}catch(ObjectDisposedException){}
        return 0;
    }
    public int OnDeviceStateChanged(IntPtr ignored,uint state){return state==1?Notify():0;}
    public int OnDeviceAdded(IntPtr ignored){return Notify();}
    public int OnDeviceRemoved(IntPtr ignored){return 0;}
    public int OnDefaultDeviceChanged(int flow,int role,IntPtr ignored){return 0;}
    public int OnPropertyValueChanged(IntPtr ignored,ArrivalKey property){return 0;}
    internal void Cancel(){Done=true;Notify();}
    public void Dispose(){Cancel();Changed.Dispose();}

    // Codes are advisory. 0 asks the host for another scan. It never grants
    // permission to dial, take a media key, or open a microphone.
    internal static int Wait(Func<bool> cancelled,Func<bool> unlocked,Func<bool> pair,
                             Func<long> clock,Func<int,bool> wait,Action<int> settle){
        int follow=0;
        while(!cancelled()){
            if(clock()>=45000)return 4;
            if(!unlocked())return 6;
            if(pair())return cancelled()?5:0;
            long remaining=45000-clock();
            if(remaining<=0)return 4;
            int gap=follow==2?125:follow==1?500:5000;
            if(wait((int)Math.Min(gap,remaining))){
                if(cancelled())return 5;
                // A Bluetooth pair may appear in two steps. Coalesce bursts.
                settle(75);
                follow=2;
            } else if(follow>0)follow--;
        }
        return 5;
    }
}

internal static partial class DotCallMeter {
    [DllImport("kernel32.dll",ExactSpelling=true)] static extern uint GetFileType(IntPtr handle);
    static bool OneActive(IDevices devices,bool capture){
        ICollection list=null;
        try {
            devices.EnumAudioEndpoints(capture?1:0,1u,out list);
            uint count;
            list.GetCount(out count);
            if(count>128)throw new InvalidOperationException();
            bool present=false;
            for(uint i=0;i<count;i++){
                IDevice endpoint=null;
                try {
                    list.Item(i,out endpoint);
                    if(IsDock(endpoint,capture)){
                        if(present)return false;
                        present=true;
                    }
                } finally {Release(endpoint);}
            }
            return present;
        } finally {Release(list);}
    }
    static int AwaitDock(){
        if(!DockTarget.Valid || GetFileType(GetStdHandle(-10))!=3)return 2;
        IDevices devices=null;
        bool registered=false;
        using(var changes=new DockArrival()){
            try {
                var parent=new Thread(new ThreadStart(delegate(){
                    try{Console.OpenStandardInput().ReadByte();}catch(Exception){}
                    finally{changes.Cancel();}
                })){IsBackground=true};
                parent.Start();
                devices=(IDevices)new Enumerator();
                devices.RegisterEndpointNotificationCallback(changes);
                registered=true;
                if(!Send("ARMED"))return 5;
                // First inspect after subscription. This covers arrivals in
                // the gap between the normal meter and this process.
                var clock=Stopwatch.StartNew();
                return DockArrival.Wait(()=>changes.Done,Unlocked,
                    ()=>OneActive(devices,false) && OneActive(devices,true),
                    ()=>clock.ElapsedMilliseconds,ms=>changes.Changed.WaitOne(ms),Thread.Sleep);
            } catch(Exception){return 3;}
            finally {
                if(registered){
                    try{devices.UnregisterEndpointNotificationCallback(changes);}catch(COMException){}
                }
                Release(devices);
                GC.KeepAlive(changes);
            }
        }
    }
}
