using System;
using System.IO;

// Notifications are hints only. The model still comes from a complete local
// status request. Only the write time of our own status file is polled.
internal sealed class VoicePulse {
    public static void Attach(System.Windows.Forms.Form window,string path,Func<bool> atHome,Action notify) {
        var lifetime=System.Diagnostics.Stopwatch.StartNew();
        var pulse=new VoicePulse();
        Func<long> latest=()=>File.GetLastWriteTimeUtc(path).Ticks;
        var timer=new System.Windows.Forms.Timer { Interval=200 };
        timer.Tick+=(sender,args)=>{
            if(window.IsDisposed || window.Disposing)return;
            try {
                bool show=window.Visible && window.WindowState!=System.Windows.Forms.FormWindowState.Minimized && atHome();
                if(pulse.Changed(lifetime.ElapsedMilliseconds,show,latest))notify();
            } catch(InvalidOperationException) { }
              catch(System.Runtime.InteropServices.COMException) { }
        };
        window.FormClosed+=(s,e)=>timer.Dispose();
        timer.Start();
    }
    long stamp;
    long next;
    bool initialized;
    public bool Changed(long now,bool visible,Func<long> readStamp) {
        if(!visible){initialized=false;return false;}
        if(initialized && now<next)return false;
        long value;
        try { value=readStamp(); }
        catch(IOException){return false;}
        catch(UnauthorizedAccessException){return false;}
        catch(System.Security.SecurityException){return false;}
        bool changed=initialized && value!=stamp;
        stamp=value;
        initialized=true;
        if(changed)next=now+900;
        return changed;
    }
}
