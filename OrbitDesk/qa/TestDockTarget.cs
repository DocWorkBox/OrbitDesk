// Offline. No COM enumeration, microphone, profiles, or audio sessions.
using System;
using System.Runtime.InteropServices;

static class TestDockTarget {
    static int Main(string[] args) {
        if(args.Length!=1)return 5;
        bool good=args[0]=="MATCH", configured=good||args[0]=="DIFFERENT";
        var g=new Guid("12345678-1234-5678-90ab-123456789abc");
        if(DockTarget.Valid!=configured)return 10;
        if(DockTarget.Same(g)!=good || DockTarget.Same(Guid.Empty))return 11;
        if(configured && DockTarget.Label!=DockTarget.Prefix+"01AF")return 12;
        if(!configured && DockTarget.Label!=DockTarget.Prefix+"[unconfigured]")return 13;
        if(!DockTarget.Test())return 14;
        string lab=DockTarget.Prefix+"01AF";
        foreach(string mic in new[]{lab,"麦克风 （"+lab+" 免提）","耳机式麦克风 ("+lab+")",
              "Headset Microphone ("+lab+" Hands-Free AG Audio)","microphone ("+lab+" HandsFree)"}){
            if(!DockTarget.Matches(mic,lab,true))return 20;
        }
        foreach(string render in new[]{lab,"扬声器（"+lab+"）","Speakers ("+lab+" Stereo)",
                    "Headphones ("+lab+" Hands-Free)"}) {
            if(!DockTarget.Matches(render,lab,false))return 21;
        }
        foreach(string other in new[]{null,"",lab+"1","Echo "+lab,"仿"+lab,"Realtek","麦克风 (Default)",
                    "Headset ("+lab+"X)","耳机式麦克风 ("+DockTarget.Prefix+"01AE)"}){
            if(DockTarget.Matches(other,lab,true)||DockTarget.Matches(other,lab,false))return 22;
        }
        if(DockTarget.Matches("麦克风 ("+lab+" Stereo)",lab,true) ||
           DockTarget.Matches("Speakers ("+lab+")",lab,true) ||
           DockTarget.Matches(lab,lab+"1",true) ||
           DockTarget.Matches("Default","Default",false) ||
           DockTarget.Matches("麦克风 ("+lab+")",lab,false))return 23;
        foreach(ushort vt in new ushort[]{72,31,0}){
            IntPtr p=vt==31?Marshal.StringToCoTaskMemUni(g.ToString("D")):Marshal.AllocCoTaskMem(16);
            if(vt!=31)Marshal.Copy(g.ToByteArray(),0,p,16);
            bool accepted=false;
            try {
                DockTarget.Check(vt,p);
                accepted=true;
            } catch(InvalidOperationException) {}
            finally{Marshal.FreeCoTaskMem(p);}
            if(accepted!=(good && vt!=0))return 15;
            try{DockTarget.Check(vt,IntPtr.Zero);return 16;}
            catch(InvalidOperationException){}
        }
        return 0;
    }
}
