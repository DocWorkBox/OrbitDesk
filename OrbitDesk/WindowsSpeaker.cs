// Classic Bluetooth only. Windows basic pairing owns every device prompt.
// Never inspect PINs, pair via a custom handler, unpair or set audio roles.
using System;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Windows.Devices.Bluetooth;
using Windows.Devices.Enumeration;
using Windows.Media.Devices;

internal sealed class WindowsSpeaker : ISpeakerRadio {
    const DeviceInformationKind Kind=DeviceInformationKind.AssociationEndpoint;
    const string Cod="System.Devices.Aep.Bluetooth.Cod.";
    const string Present="System.Devices.Aep.IsPresent";
    static readonly string[] Props={Present,Cod+"Major",Cod+"Services.Audio",Cod+"Services.Rendering"};
    static object Get(DeviceInformation d,string key){
        object v;
        return d.Properties.TryGetValue(key,out v)?v:null;
    }
    static SpeakerRow Read(DeviceInformation d,bool keep){
        if(d==null || d.Kind!=Kind || d.Pairing==null)return null;
        var x=new SpeakerRow{Id=d.Id,Name=d.Name};
        if(x.Suffix==null)return null;
        x.Present=true.Equals(Get(d,Present));
        x.Paired=d.Pairing.IsPaired;
        x.Available=d.Pairing.CanPair;
        object major=Get(d,Cod+"Major");
        x.Major=major is ushort?(int)(ushort)major:-1;
        x.Audio=true.Equals(Get(d,Cod+"Services.Audio"));
        x.Render=true.Equals(Get(d,Cod+"Services.Rendering"));
        if(keep)x.Handle=d;
        return x;
    }
    public async Task<SpeakerRow[]> List(bool paired){
        string selector=BluetoothDevice.GetDeviceSelectorFromPairingState(paired);
        if(String.IsNullOrEmpty(selector))throw new InvalidOperationException();
        using(var limit=new CancellationTokenSource(paired?7000:48000)){
            var rows=await DeviceInformation.FindAllAsync(selector,Props,Kind).AsTask(limit.Token);
            return rows.Select(d=>Read(d,false)).Where(x=>x!=null).ToArray();
        }
    }
    public async Task<SpeakerRow> Refresh(string id){
        using(var limit=new CancellationTokenSource(8000)){
            var row=await DeviceInformation.CreateFromIdAsync(id,Props,Kind).AsTask(limit.Token);
            return Read(row,true);
        }
    }
    public async Task<string> Pair(SpeakerRow row){
        var device=row.Handle as DeviceInformation;
        row.Handle=null;
        var current=Read(device,false);
        if(current==null || current.Id!=row.Id || current.Name!=row.Name || !current.Eligible)
            throw new InvalidOperationException();
        var result=await device.Pairing.PairAsync().AsTask();
        return result.Status.ToString();
    }
    public string[] Defaults(){
        return new[]{
            MediaDevice.GetDefaultAudioRenderId(AudioDeviceRole.Default),
            MediaDevice.GetDefaultAudioRenderId(AudioDeviceRole.Communications),
            MediaDevice.GetDefaultAudioCaptureId(AudioDeviceRole.Default),
            MediaDevice.GetDefaultAudioCaptureId(AudioDeviceRole.Communications)};
    }
    public Task Pause(){return Task.Delay(950);}
}
