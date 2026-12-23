using System;
using System.IO;

internal static class TestVoicePulse {
    static int count;
    static void Expect(bool value) { if(!value) throw new InvalidDataException("Check "+(count+1)); count++; }
    static void Main() {
        var pulse=new VoicePulse();
        int calls=0;
        long stamp=11;
        Func<long> read=()=>{calls++;return stamp;};
        Expect(!pulse.Changed(0,false,read) && calls==0);
        Expect(!pulse.Changed(150,true,read) && calls==1);
        Expect(!pulse.Changed(300,true,read));
        stamp=12;
        Expect(pulse.Changed(450,true,read));
        Expect(!pulse.Changed(600,true,read));
        stamp=13;
        Expect(!pulse.Changed(750,true,read));
        stamp=14;
        Expect(!pulse.Changed(1200,true,read));
        Expect(pulse.Changed(1350,true,read));
        Expect(!pulse.Changed(3000,true,read));
        stamp=15;
        Expect(!pulse.Changed(3200,false,read));
        Expect(!pulse.Changed(3900,true,read));
        stamp=0;
        Expect(pulse.Changed(4050,true,read));
        Expect(!pulse.Changed(6000,true,()=>{throw new IOException();}));
        Expect(!pulse.Changed(6200,true,()=>{throw new UnauthorizedAccessException();}));
        stamp=99;
        Expect(pulse.Changed(6400,true,read));
        // Exercise atomic replacement with a real, isolated temporary file.
        var test=new VoicePulse();
        var path=Path.Combine(Path.GetTempPath(),"desk-pulse-"+Guid.NewGuid().ToString("N")+".json");
        var tmp=path+".tmp";
        try {
            Func<long> info=()=>File.GetLastWriteTimeUtc(path).Ticks;
            Expect(!test.Changed(0,true,info));
            File.WriteAllText(tmp,"{}"); File.Move(tmp,path);
            Expect(test.Changed(100,true,info));
            Expect(!test.Changed(1500,true,info));
            File.WriteAllText(tmp,"{}");
            File.SetLastWriteTimeUtc(tmp,File.GetLastWriteTimeUtc(path).AddSeconds(2));
            File.Replace(tmp,path,null);
            Expect(test.Changed(2000,true,info));
            File.Delete(path);
            Expect(test.Changed(3000,true,info));
        } finally {
            if(File.Exists(tmp))File.Delete(tmp);
            if(File.Exists(path))File.Delete(path);
        }
        Console.WriteLine("VOICE_PULSE_OK "+count);
    }
}
