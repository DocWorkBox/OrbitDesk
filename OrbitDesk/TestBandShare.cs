using System;
using System.IO;
using System.Drawing;
using System.Drawing.Imaging;
using ZXing;
using ZXing.QrCode;

// Entirely synthetic owner selection, including tests that use the Windows vault.
// No credentials, real profiles, microphone, Bluetooth or external application.
static class TestBandShare {
    const string Prefix="https://astrobox.online/open?";
    const string Name="小米手环9 NFC版";
    const string Address="0200000012ab";
    static readonly string Id=BandVault.Identifier(Convert.ToInt64(Address,16));
    static readonly string Other=BandVault.Identifier(0x020000004444);
    static readonly string Code=Guid.NewGuid().ToString("N");
    static readonly string Query="source=deviceQr&name="+Name+"&mac="+Address+"&authkey="+Code;
    static int checks;
    static void Need(bool ok){if(!ok)throw new InvalidOperationException("check "+(checks+1));checks++;}
    static void Parse(string value,string id,ShareStatus expected){
        string grant="obsolete";
        Need(BandShare.Parse(value,id,out grant)==expected);
        Need(expected==ShareStatus.Match?grant==Code+"."+Address:grant==null);
    }
    static Bitmap Qr(string v){
        return new BarcodeWriter{Format=BarcodeFormat.QR_CODE,Options=new QrCodeEncodingOptions{
            Width=375,Height=375,Margin=4,CharacterSet="UTF-8"}}.Write(v);
    }
    static byte[] Encode(Bitmap b){
        using(var ms=new MemoryStream()){b.Save(ms,ImageFormat.Png);return ms.ToArray();}
    }
    static void Decode(byte[] data, ShareStatus expected){
        string grant="obsolete";
        Need(BandShare.DecodePng(data,Id,out grant)==expected);
        Need(expected==ShareStatus.Match?grant==Code+"."+Address:grant==null);
    }
    static int Main(){
        try{
            var standard=Prefix+Query;
            Need(ConfirmBandShare.Scope("",Address)==Id);
            Need(ConfirmBandShare.Scope("","02-00-00-00-12-AB")==Id);
            Need(ConfirmBandShare.Scope(Id,"")==Id);
            Need(ConfirmBandShare.Scope(Other,Address)==Other);
            foreach(string v in new[]{"",null,"ABC","ffffffffffff","000000000000","02:00:00:00-12:AB",Address+"x"})
                Need(ConfirmBandShare.Scope("",v)==null);
            Parse(standard,Id,ShareStatus.Match);
            // Pasting is initiated by the owner inside the masked native text
            // box. It may never silently change or infer the selected device.
            foreach(string prefix in new[]{Prefix,"https://oronbox.zxor.org/open?","oronbox://open?"}){
                string grant=null;
                var link=prefix+Query.Replace(Name,Uri.EscapeDataString(Name).Replace("%20","+"));
                Need(ConfirmBandShare.TypedGrant(link,Id,"",out grant)==ShareStatus.Match && grant==Code+"."+Address);
                Need(ConfirmBandShare.TypedGrant(link,"","02-00-00-00-12-AB",out grant)==ShareStatus.Match && grant==Code+"."+Address);
                Need(ConfirmBandShare.TypedGrant(link,Other,Address,out grant)==ShareStatus.WrongDevice && grant==null);
                Need(ConfirmBandShare.TypedGrant(link,"","",out grant)==ShareStatus.Invalid && grant==null);
                Need(ConfirmBandShare.TypedGrant(link,"","020000004444",out grant)==ShareStatus.WrongDevice && grant==null);
                Need(ConfirmBandShare.TypedGrant(link+"#other",Id,"",out grant)==ShareStatus.Invalid && grant==null);
                Need(ConfirmBandShare.TypedGrant(prefix+Query.Replace(Name,"Mi Band 9 Pro"),Id,"",out grant)==ShareStatus.WrongModel && grant==null);
            }
            {
                string grant="stale";
                Need(ConfirmBandShare.TypedGrant(Code,Id,"",out grant)==ShareStatus.Match && grant==Code);
                Need(ConfirmBandShare.TypedGrant(Code,"",Address,out grant)==ShareStatus.Match && grant==Code+"."+Address);
                Need(ConfirmBandShare.TypedGrant(Code,"","",out grant)==ShareStatus.Invalid && grant==null);
                Need(ConfirmBandShare.TypedGrant(Code,"12345",Address,out grant)==ShareStatus.Invalid && grant==null);
                foreach(string other in new[]{null,"",Code+"a",Code+"."+Address,standard+"\n",standard+" ",standard+"\u0000",standard+standard,
                        "https://example.invalid/?"+Query,"https://astrobox.online/open?source=deviceQr&authkey="+Code,"file:///C:/private.txt",new string('q',1025)})
                    Need(ConfirmBandShare.TypedGrant(other,Id,"",out grant)==ShareStatus.Invalid && grant==null);
            }
            foreach(string model in new[]{"Xiaomi Smart Band 9 NFC 01af","小米手环 9 NFC版 019F","Mi Band 9 NFC-A9FF",
                    "Xiaomi Smart Band 9 NFC_A0BC","Mi Band 9 NFC","小米手环９　ＮＦＣ版","Xiaomi Smart Band 9_7F9A",
                    "Xiaomi Band 9-7F9A","Mi Band 9 7F9A","小米手环 9 7F9A"})
                Parse(standard.Replace(Name,Uri.EscapeDataString(model)),Id,ShareStatus.Match);
            foreach(string model in new[]{"小米手环9","Xiaomi Smart Band 9 NFCfead","Mi Band 9 5219 Extra",
                    "Xiaomi Smart Band 9 Pro 7F9A","Mi Band 9 Active A012","小米手环9 N F C","Xiaomi Smart Band 9 NFC ab cd"})
                Parse(standard.Replace(Name,Uri.EscapeDataString(model)),Id,ShareStatus.WrongModel);
            Parse(standard,Other,ShareStatus.WrongDevice);
            Parse(standard.Replace(Name,"Xiaomi Smart Band 9 Pro"),Id,ShareStatus.WrongModel);
            Parse(standard.Replace(Name,"小米手环 9 Active"),Id,ShareStatus.WrongModel);
            foreach(var prefix in new[]{Prefix,"https://oronbox.zxor.org/open?","oronbox://open?"}){
                Parse(prefix+Query.Replace(Name,Uri.EscapeDataString(Name).Replace("%20","+")),Id,ShareStatus.Match);
                Parse(prefix+Query.Replace(Name,"Xiaomi+Smart+Band+9+12AB").Replace(Address,"02%3A00%3A00%3A00%3A12%3AAB"),Id,ShareStatus.Match);
                Parse(prefix+"authkey="+Code+"&mac=02-00-00-00-12-AB&name=Mi+Smart+Band+9+NFC&source=deviceQr",Id,ShareStatus.Match);
            }
            foreach(string reject in new[]{null,"",Code,standard+"#x",standard+"\r",standard+"&",standard+" ",
                    standard.Replace("https://","http://"),standard.Replace("online/","online@invalid/"),
                    standard.Replace("online/","online:443/"),standard.Replace("online/","online.bad/"),
                    standard.Replace("deviceQr","device"),standard.Replace("source","s%6furce"),standard.Replace("source=","source=source="),
                    standard.Replace("&mac=","&mac="+Address+"&mac="),standard+"&other=true",standard+"&authkey="+Code,
                    standard.Replace("&name=","&name=%"),standard.Replace("&name=","&name=%00"),standard.Replace(Name,""),
                    standard.Replace(Code,""),standard.Replace(Code,Code+"0"),standard.Replace(Code,Code.Substring(1)),
                    standard.Replace(Code,new string('z',32)),standard.Replace(Address,"000000000000"),
                    standard.Replace(Address,"ffffffffffff"),standard.Replace(Address,"02000:00012AB"),
                    standard.Replace(Address,"02:00-00:00:12:AB"),standard.Replace(Name,new string('x',2050))})
                Parse(reject,Id,ShareStatus.Invalid);
            string read=null;
            byte[] picture;
            using(var a=Qr(standard))using(var b=Qr("ordinary text")){
                picture=Encode(a);
                Decode(picture,ShareStatus.Match);
                Decode(Encode(b),ShareStatus.Invalid);
                using(var two=new Bitmap(a.Width*2,a.Height)){
                    using(var g=Graphics.FromImage(two)){g.DrawImageUnscaled(a,0,0);g.DrawImageUnscaled(b,a.Width,0);}
                    Decode(Encode(two),ShareStatus.Many);
                }
                using(var blank=new Bitmap(256,256)){Decode(Encode(blank),ShareStatus.NotFound);}
            }
            var tooWide=(byte[])picture.Clone();tooWide[16]=0x01;
            Decode(tooWide,ShareStatus.BadImage);
            Decode(new byte[4*1024*1024+1],ShareStatus.BadImage);
            Decode(new byte[0],ShareStatus.BadImage);
            var trailer=new byte[picture.Length+1];picture.CopyTo(trailer,0);Decode(trailer,ShareStatus.BadImage);
            foreach(var denied in new[]{@"\\invalid\share\device.png","relative.png","https://invalid/p.png",
                    @"C:\device.png:stream.png",@"C:\a\..\device.png",@"C:\a.gif"}){
                Need(BandShare.FromFile(denied,Id,out read)==ShareStatus.BadImage && read==null);
            }
            string path=Path.Combine(Path.GetTempPath(),"orbit-demo-"+Guid.NewGuid().ToString("N")+".png");
            using(var f=new FileStream(path,FileMode.CreateNew,FileAccess.Write))f.Write(picture,0,picture.Length);
            try{
                Need(BandShare.FromFile(path,Other,out read)==ShareStatus.WrongDevice && read==null);
                Need(BandShare.FromFile(path,Id,out read)==ShareStatus.Match && read==Code+"."+Address);
            }finally{File.Delete(path);}
            Console.WriteLine("OK synthetic device migration: "+checks+" assertions");return 0;
        }catch(Exception e){Console.Error.WriteLine("Failed at assertion "+(checks+1)+" ("+e.GetType().Name+")");return 1;}
    }
}
