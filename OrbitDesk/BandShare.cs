using System;
using System.IO;
using System.Text;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using System.Drawing;
using System.Drawing.Imaging;
using ZXing;

enum ShareStatus { Invalid, WrongDevice, WrongModel, NotFound, Many, BadImage, Match }

// Parse an owner-selected single-device share as inert data. Never follow links.
// Only the native dialog has access to the result. The selected Bluetooth
// record, not the input file, decides which device can enter verification.
static class BandShare {
    const int MaxBytes=4*1024*1024;
    static readonly string[] Prefixes={
        "https://astrobox.online/open?", "https://oronbox.zxor.org/open?", "oronbox://open?"
    };
    static readonly UTF8Encoding Utf8=new UTF8Encoding(false,true);
    static string Decode(string text) {
        if(text.Length==0 || Regex.IsMatch(text,@"%(?![0-9a-fA-F]{2})"))return null;
        byte[] bytes=Utf8.GetBytes(text.Replace('+',' '));
        try{
            int n=0;
            for(int i=0;i<bytes.Length;i++){
                byte current=bytes[i];
                if(current==37){
                    current=Convert.ToByte(Encoding.ASCII.GetString(bytes,i+1,2),16);i+=2;
                }
                bytes[n++]=current;
            }
            var value=Utf8.GetString(bytes,0,n);
            return Regex.IsMatch(value,@"[\p{Cc}\p{Cf}&#=%]")?null:value;
        }finally{Array.Clear(bytes,0,bytes.Length);}
    }
    static bool IsBand(string name){
        // Some official Windows records omit NFC. The owner must still confirm
        // the 9 NFC model in the native dialog. No fuzzy product matching.
        if(name.Length>64)return false;
        string normalized=name.Normalize(NormalizationForm.FormKC);
        if(!Regex.IsMatch(normalized,@"\A[a-zA-Z0-9 _小米手环版-]+\z"))return false;
        string label=Regex.Replace(normalized,@" +"," ").Trim(' ').ToLowerInvariant();
        const string product=@"\A(?:小米手环|(?:xiaomi|mi) *(?:smart *)?band) *9";
        const string suffix=@"[ _-][a-f0-9]{4}";
        return Regex.IsMatch(label,product+suffix+@"\z") ||
               Regex.IsMatch(label,product+@" *nfc(?: *版)?(?:"+suffix+@")?\z");
    }
    public static ShareStatus Parse(string text,string selected,out string grant){
        grant=null;
        try{
            if(String.IsNullOrEmpty(text)||text.Length>1024 || String.IsNullOrEmpty(selected) ||
               !Regex.IsMatch(selected,@"\A[a-f0-9]{16}\z") || text.IndexOf('#')!=-1 || text.Trim()!=text)
                return ShareStatus.Invalid;
            string prefix=Array.Find(Prefixes,s=>text.StartsWith(s,StringComparison.Ordinal));
            if(prefix==null)return ShareStatus.Invalid;
            string[] fields=text.Substring(prefix.Length).Split('&');
            if(fields.Length!=4)return ShareStatus.Invalid;
            var parts=new Dictionary<string,string>(StringComparer.Ordinal);
            foreach(string field in fields){
                int split=field.IndexOf('=');
                if(split<=0 || split!=field.LastIndexOf('='))return ShareStatus.Invalid;
                string name=field.Substring(0,split);
                if((name!="source" && name!="name" && name!="mac" && name!="authkey") || parts.ContainsKey(name))
                    return ShareStatus.Invalid;
                string raw=field.Substring(split+1);
                string val=(name=="mac" || name=="name")?Decode(raw):raw;
                if(String.IsNullOrWhiteSpace(val))return ShareStatus.Invalid;
                parts.Add(name,val);
            }
            string device=parts["mac"],code=parts["authkey"];
            if(parts["source"]!="deviceQr" || parts["name"].Length>80 ||
               !Regex.IsMatch(code,@"\A[0-9a-fA-F]{32}\z") ||
               !Regex.IsMatch(device,@"\A(?:[a-fA-F0-9]{12}|(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}|(?:[a-fA-F0-9]{2}-){5}[a-fA-F0-9]{2})\z"))
                return ShareStatus.Invalid;
            device=device.Replace(":","").Replace("-","").ToLowerInvariant();
            long address=Convert.ToInt64(device,16);
            if(address<=0 || address>=0xffffffffffffL)return ShareStatus.Invalid;
            if(BandVault.Identifier(address)!=selected)return ShareStatus.WrongDevice;
            if(!IsBand(parts["name"]))return ShareStatus.WrongModel;
            grant=code+"."+device;
            return ShareStatus.Match;
        }catch(ArgumentException){return ShareStatus.Invalid;}
        catch(System.FormatException){return ShareStatus.Invalid;}
    }
    static uint Number(byte[] b,int i){
        return ((uint)b[i]<<24)|((uint)b[i+1]<<16)|((uint)b[i+2]<<8)|b[i+3];
    }
    // Validate size and a single PNG stream before GDI+ allocates a raster.
    static bool BoundedPng(byte[] b,out int w,out int h){
        w=h=0;
        if(b==null || b.Length<57 || b.Length>MaxBytes || Number(b,0)!=0x89504e47 || Number(b,4)!=0x0d0a1a0a ||
           Number(b,8)!=13 || Number(b,12)!=0x49484452)return false;
        w=(int)Number(b,16);h=(int)Number(b,20);
        if(w<64 || h<64 || w>2560 || h>2560 || w*h>4194304 || b[24]>8 || b[26]!=0 || b[27]!=0 || b[28]!=0)return false;
        int pos=33;
        bool data=false;
        for(int i=0;i<4096 && pos<=b.Length-12;i++){
            uint n=Number(b,pos);
            if(n>b.Length-pos-12)return false;
            string kind=Encoding.ASCII.GetString(b,pos+4,4);
            pos+=(int)n+12;
            if(kind=="IEND")return data && n==0 && pos==b.Length;
            if(kind=="IDAT")data=true;
            if(kind=="IHDR" || kind=="acTL" || kind=="fcTL" || kind=="fdAT" ||
               kind=="iCCP" || kind=="zTXt" || kind=="iTXt" || kind=="eXIf")return false;
        }
        return false;
    }
    public static ShareStatus DecodePng(byte[] data,string selected,out string grant) {
        grant=null;
        int w,h;
        if(!BoundedPng(data,out w,out h))return ShareStatus.BadImage;
        try{
            using(var input=new MemoryStream(data,false))
            using(var picture=Image.FromStream(input,false,true))
            using(var target=new Bitmap(w,h,PixelFormat.Format24bppRgb)){
                if(picture.Width!=w || picture.Height!=h || picture.RawFormat.Guid!=ImageFormat.Png.Guid)
                    return ShareStatus.BadImage;
                using(var canvas=Graphics.FromImage(target)){
                    canvas.Clear(Color.White);
                    canvas.DrawImageUnscaled(picture,0,0);
                }
                var reader=new BarcodeReader();
                reader.Options.CharacterSet="UTF-8";
                reader.Options.PossibleFormats=new List<BarcodeFormat>{BarcodeFormat.QR_CODE};
                reader.Options.TryHarder=true;
                var codes=reader.DecodeMultiple(target);
                if(codes==null || codes.Length==0)return ShareStatus.NotFound;
                if(codes.Length!=1)return ShareStatus.Many;
                if(codes[0].BarcodeFormat!=BarcodeFormat.QR_CODE)return ShareStatus.Invalid;
                return Parse(codes[0].Text,selected,out grant);
            }
        }catch{return ShareStatus.BadImage;}
    }
    public static ShareStatus FromFile(string path,string selected,out string grant){
        grant=null;
        byte[] bytes=null;
        try{
            if(!OrbitFolders.Valid(path) || !String.Equals(Path.GetExtension(path),".png",StringComparison.OrdinalIgnoreCase)
                || new DriveInfo(path.Substring(0,3)).DriveType!=DriveType.Fixed)return ShareStatus.BadImage;
            string folder=path.Substring(0,3);
            foreach(string part in path.Substring(3).Split('\\')){
                folder=Path.Combine(folder,part);
                if((File.GetAttributes(folder)&(FileAttributes.ReparsePoint|FileAttributes.Offline))!=0)return ShareStatus.BadImage;
            }
            using(var file=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read)){
                if(file.Length>MaxBytes || file.Length<57)return ShareStatus.BadImage;
                bytes=new byte[(int)file.Length];
                int position=0;
                while(position<bytes.Length){
                    int n=file.Read(bytes,position,bytes.Length-position);
                    if(n<=0)return ShareStatus.BadImage;
                    position+=n;
                }
            }
            return DecodePng(bytes,selected,out grant);
        }catch{return ShareStatus.BadImage;}
        finally{if(bytes!=null)Array.Clear(bytes,0,bytes.Length);}
    }
}
