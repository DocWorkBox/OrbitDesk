using System;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

// Only preselected build artifacts. The rendered UI cannot supply a path,
// change the source, request installation or overwrite an existing file.
static class LocalKit {
    public static bool Match(byte[] data,int length,string pin){
        if(data==null || data.Length!=length)return false;
        using(var sha=SHA256.Create()){
            var actual=BitConverter.ToString(sha.ComputeHash(data)).Replace("-","");
            return String.Equals(actual,pin,StringComparison.OrdinalIgnoreCase);
        }
    }
    public static byte[] Read(Stream input,int length,Func<byte[],bool> match){
        if(input==null || input.Length!=length)return null;
        var data=new byte[length];int off=0;
        while(off<length){
            int got=input.Read(data,off,length-off);
            if(got<=0)return null;
            off+=got;
        }
        return input.ReadByte()==-1 && match(data)?data:null;
    }
    public static bool LocalFile(string file,string ext){
        if(String.IsNullOrEmpty(file) || !Regex.IsMatch(file,@"\A[A-Za-z]:\\[^:\x00-\x1f]+\z")
           || !String.Equals(Path.GetExtension(file),ext,StringComparison.OrdinalIgnoreCase)
           || !String.Equals(Path.GetFullPath(file),file,StringComparison.OrdinalIgnoreCase))return false;
        var drive=new DriveInfo(Path.GetPathRoot(file));
        if(drive.DriveType!=DriveType.Fixed && drive.DriveType!=DriveType.Removable)return false;
        string name=Path.GetFileName(file);
        if(name.Length<=ext.Length || name.IndexOfAny(Path.GetInvalidFileNameChars())!=-1 ||
           Regex.IsMatch(name,@"\A(CON|AUX|NUL|PRN|COM[0-9¹²³]|LPT[0-9¹²³]|CONIN\$|CONOUT\$) *\.",RegexOptions.IgnoreCase|RegexOptions.CultureInvariant))return false;
        for(var d=new DirectoryInfo(Path.GetDirectoryName(file));d!=null;d=d.Parent)
            if(!d.Exists || (d.Attributes&FileAttributes.ReparsePoint)!=0)return false;
        return true;
    }
    public static bool Export(string file,string ext,Func<byte[]> read,Func<byte[],bool> match){
        try{
            if(!LocalFile(file,ext) || File.Exists(file))return false;
            byte[] data=read();
            if(data==null)return false;
            using(var output=new FileStream(file,FileMode.CreateNew,FileAccess.ReadWrite,FileShare.None)){
                output.Write(data,0,data.Length);
                output.Flush(true);
                output.Position=0;
                return Read(output,data.Length,match)!=null;
            }
        }catch(Exception){return false;}
    }
}

static class PhoneKit {
    public const string Name="OrbitPhone-0.6.0-lab.apk";
    const string Entry="Orbit.Phone.Lab";
    const int Length=1982805;
    const string Pin="a6d551e427f36eb591db26417f44383329d7005e41e32e9982be4ceaedc26746";
    public static bool Included{get{return Assembly.GetExecutingAssembly().GetManifestResourceInfo(Entry)!=null;}}
    public static bool Match(byte[] data){return LocalKit.Match(data,Length,Pin);}
    static byte[] Read(){
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(Entry))
            return LocalKit.Read(stream,Length,Match);
    }
    public static bool Test(){return !Included || Read()!=null;}
    public static bool Export(string file){return LocalKit.Export(file,".apk",Read,Match);}
}

static class BandKit {
    public const string Name="OrbitPet-V1.rpk";
    const int Length=1872030;
    const string Pin="564f1be0c164819eb8429818cdbae79aca393e130ec2684ec8fbea72d2370a4a";
    static readonly string Source=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,
        "engine","_internal","OrbitDesk","band","assets","OrbitPet-V1.rpk");
    public static bool Included{get{return File.Exists(Source);}}
    public static bool Match(byte[] data){return LocalKit.Match(data,Length,Pin);}
    static byte[] Read(){
        if(!LocalKit.LocalFile(Source,".rpk") || (File.GetAttributes(Source)&FileAttributes.ReparsePoint)!=0)return null;
        using(var stream=new FileStream(Source,FileMode.Open,FileAccess.Read,FileShare.Read))
            return LocalKit.Read(stream,Length,Match);
    }
    public static bool Test(){return Included && Read()!=null;}
    public static bool Export(string file){return LocalKit.Export(file,".rpk",Read,Match);}
}
