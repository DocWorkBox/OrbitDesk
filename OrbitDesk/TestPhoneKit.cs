using System;
using System.IO;
using System.Security.Cryptography;

// Local QA. Only creates a fresh test directory under the developer build tree.
class TestPhoneKit {
    static int Main(string[] args) {
        if(args.Length!=0 || !PhoneKit.Included)return 1;
        string folder=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"phone-save-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        string file=Path.Combine(folder,PhoneKit.Name);
        if(!PhoneKit.Export(file))return 2;
        byte[] apk=File.ReadAllBytes(file);
        if(!PhoneKit.Match(apk))return 3;
        apk[80]^=1;
        if(PhoneKit.Match(apk) || PhoneKit.Match(new byte[0]) || PhoneKit.Match(null))return 4;
        var existing=Path.Combine(folder,"existing.apk");
        File.WriteAllText(existing,"keep this content");
        foreach(string bad in new[]{null,"",file,existing,Path.Combine(folder,"firmware.bin"),
            Path.Combine(folder,"desktop.exe"),Path.Combine(folder,"test.txt:extra.apk"),
            "relative.apk",@"\\invalid.example\blocked\fake.apk"}) {
            if(PhoneKit.Export(bad))return 5;
        }
        if(File.ReadAllText(existing)!="keep this content")return 6;
        Console.WriteLine("PASS verified local APK, damaged content, blocked overwrite, wrong types, alternate stream and network path");
        string pet=Path.Combine(folder,BandKit.Name);
        if(!BandKit.Included || !BandKit.Test() || !BandKit.Export(pet))return 7;
        var data=File.ReadAllBytes(pet);
        if(data.Length!=1872030 || !BandKit.Match(data) || BandKit.Match(apk) || PhoneKit.Match(data))return 8;
        data[1]^=0x10;
        if(BandKit.Match(data) || BandKit.Match(null) || BandKit.Match(new byte[4]))return 9;
        foreach(string bad in new[]{null,"",file,pet,existing,Path.Combine(folder,"file.exe"),
            Path.Combine(folder,"new.txt:extra.rpk"),"relative.rpk",Path.Combine(folder,"COM1.rpk"),
            @"\\invalid.example\blocked\fake.rpk"}) {
            if(BandKit.Export(bad))return 10;
        }
        var input=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"engine","_internal","OrbitDesk","band","assets","OrbitPet-V1.rpk");
        if(!File.Exists(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"test-sandbox")))return 11;
        File.WriteAllBytes(input,data);
        var reject=Path.Combine(folder,"reject.rpk");
        if(BandKit.Test() || BandKit.Export(reject) || File.Exists(reject))return 12;
        if(!BandKit.Match(File.ReadAllBytes(pet)))return 13;
        Console.WriteLine("PASS V1 RPK, exact length and digest, fresh local file only, damaged source refused");
        return 0;
    }
}
