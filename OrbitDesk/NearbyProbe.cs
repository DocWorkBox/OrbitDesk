// One explicit LE check of a name or public product header. Never infer ownership.
using System;
using System.Diagnostics;
using System.Text.RegularExpressions;
using System.Threading;
using Windows.Devices.Bluetooth;
using Windows.Storage.Streams;
using Windows.Devices.Bluetooth.Advertisement;
using Map=System.Collections.Generic.Dictionary<string,object>;

internal sealed class NearbyNames {
    const RegexOptions Rules=RegexOptions.CultureInvariant;
    static readonly Regex Band=new Regex(@"\A(?:(?:(?:XIAOMI|MI)? *(?:SMART *)?BAND *9|小米手环 *9)(?<tag> *NFC(?: *版)?)?(?:[ _-]?[A-F0-9]{4})?|N66(?<tag> *NFC)?)\z",Rules);
    static readonly Regex Dock=new Regex(@"\A(?:小米手环 *)?多功能桌搭 *([A-F0-9]{4})\z",Rules);
    readonly DateTimeOffset start;
    readonly string suffix;
    int level,received,product;
    internal string Outcome(){
        return Volatile.Read(ref received)==0?"quiet":Read();
    }
    internal static bool Suffix(string value){
        return value!=null && value.Length==4 && Regex.IsMatch(value,@"\A[0-9A-F]{4}\z",Rules);
    }
    internal NearbyNames(string selectedSuffix,DateTimeOffset started){
        if(selectedSuffix!=null && !Suffix(selectedSuffix))throw new ArgumentException();
        start=started;suffix=selectedSuffix;
    }
    // Total length includes the 16-bit Service Data UUID. Read at most six
    // bytes: UUID, control flags, product. No addresses or event fields.
    internal static int MatchHeader(ushort service,byte flags,ushort code,uint length){
        uint min=7U+((flags&16)!=0?6U:0U)+((flags&32)!=0?1U:0U);
        if(service!=0xFE95 || length<min || length>255)return 0;
        return code==17576?2:(code==17575 || code==17992)?1:0;
    }
    internal void AcceptProduct(DateTimeOffset stamp,DateTimeOffset now,int hint){
        if(suffix!=null || stamp<start || stamp>now || now>start.AddSeconds(10) || (hint!=1 && hint!=2))return;
        Interlocked.Exchange(ref received,1);
        if(hint==2)Interlocked.Exchange(ref product,2);
        else Interlocked.CompareExchange(ref product,1,0);
    }
    internal void Accept(DateTimeOffset stamp,DateTimeOffset now,string name){
        if(stamp<start || stamp>now || now>start.AddSeconds(10))return;
        Interlocked.Exchange(ref received,1);
        if(String.IsNullOrEmpty(name) || name.Length>64)return;
        // Only these literal characters can make up an expected LocalName.
        foreach(char ch in name){
            if(!(ch>='a' && ch<='z') && !(ch>='A' && ch<='Z') && !(ch>='0' && ch<='9') &&
                " -_小米手环版多功能桌搭".IndexOf(ch)<0)return;
        }
        string upper=name.Trim(' ').ToUpperInvariant();
        if(suffix!=null){
            var exact=Dock.Match(upper);
            if(exact.Success && exact.Groups[1].Value==suffix)Interlocked.Exchange(ref level,1);
            return;
        }
        if(upper.StartsWith("BAND",StringComparison.Ordinal))return;
        var band=Band.Match(upper);
        if(!band.Success)return;
        if(band.Groups["tag"].Success)Interlocked.Exchange(ref level,2);
        else Interlocked.CompareExchange(ref level,1,0);
    }
    internal string Read(){
        int result=Volatile.Read(ref level);
        if(suffix!=null)return result==0?"none":"dock";
        int hint=Volatile.Read(ref product);
        if(hint==2)return "nfcpid";
        if(result==2)return "nfc";
        if(hint==1)return "band9pid";
        return result==1?"band9":"none";
    }
}

internal static class NearbyProbe {
    internal static bool CanScan(Map status,string suffix){
        try{
            if(!true.Equals(status["ok"]))return false;
            var link=(Map)((Map)status["band"])["link"];
            if(!false.Equals(link["running"]))return false;
            if(suffix!=null && (!NearbyNames.Suffix(suffix) || !suffix.Equals(((Map)status["dock"])["suffix"])))return false;
            var v=(Map)status["voice"];
            if(!false.Equals(v["panel_only"]))return false;
            if(false.Equals(v["running"]))return true;
            if(!true.Equals(v["running"]) || !true.Equals(v["fresh"]))return false;
            string state=v["state"] as string;
            return state=="LOCAL_KEYWORD" || state=="BUTTON_READY" || state=="DOCK_OFFLINE";
        }catch{return false;}
    }
    internal static string Run(string suffix,CancellationToken stop){
        if(stop.IsCancellationRequested)return "cancelled";
        var watcher=(BluetoothLEAdvertisementWatcher)null;
        Windows.Foundation.TypedEventHandler<BluetoothLEAdvertisementWatcher,BluetoothLEAdvertisementReceivedEventArgs> received=null;
        Windows.Foundation.TypedEventHandler<BluetoothLEAdvertisementWatcher,BluetoothLEAdvertisementWatcherStoppedEventArgs> ended=null;
        int failed=0;
        try{
            watcher=new BluetoothLEAdvertisementWatcher();
            watcher.ScanningMode=BluetoothLEScanningMode.Active;
            var seen=new NearbyNames(suffix,DateTimeOffset.UtcNow);
            received=(sender,e)=>{
                try{
                    if(stop.IsCancellationRequested)return;
                    var now=DateTimeOffset.UtcNow;
                    seen.Accept(e.Timestamp,now,e.Advertisement.LocalName);
                    if(suffix!=null || stop.IsCancellationRequested)return;
                    foreach(var field in e.Advertisement.GetSectionsByType(0x16)){
                        var data=field.Data;
                        if(data==null || data.Length<7 || data.Length>255)continue;
                        using(var reader=DataReader.FromBuffer(data)){
                            reader.ByteOrder=ByteOrder.LittleEndian;
                            ushort service=reader.ReadUInt16();
                            if(service!=0xFE95)continue;
                            byte flags=reader.ReadByte();
                            reader.ReadByte();
                            int hint=NearbyNames.MatchHeader(service,flags,reader.ReadUInt16(),data.Length);
                            if(hint!=0)seen.AcceptProduct(e.Timestamp,now,hint);
                        }
                    }
                }catch{Interlocked.Exchange(ref failed,1);}
            };
            ended=(sender,e)=>{
                try{Interlocked.Exchange(ref failed,e.Error==BluetoothError.RadioNotAvailable?2:1);}
                catch{Interlocked.Exchange(ref failed,1);}
            };
            if(stop.IsCancellationRequested)return "cancelled";
            watcher.Received+=received;
            watcher.Stopped+=ended;
            var watch=Stopwatch.StartNew();
            watcher.Start();
            long started=-1;
            while(!stop.IsCancellationRequested){
                var state=watcher.Status;
                long ms=watch.ElapsedMilliseconds;
                int err=Volatile.Read(ref failed);
                if(err!=0 || ms>=9500)return err==2?"radio":"unavailable";
                if(state==BluetoothLEAdvertisementWatcherStatus.Started){
                    if(started<0)started=ms;
                    if(ms-started>=6500){
                        return stop.IsCancellationRequested?"cancelled":seen.Outcome();
                    }
                }else if(started>=0 || state!=BluetoothLEAdvertisementWatcherStatus.Created || ms>=2000)
                    return "unavailable";
                if(stop.WaitHandle.WaitOne(80))break;
            }
            return "cancelled";
        }catch{return "unavailable";}
        finally{
            if(watcher!=null){
                try{watcher.Stop();}catch{}
                try{if(received!=null)watcher.Received-=received;}catch{}
                try{if(ended!=null)watcher.Stopped-=ended;}catch{}
            }
        }
    }
}
