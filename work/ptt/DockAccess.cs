// Read-only, on demand. This checks the local keyword process, not WebView2.
// Only the two bounded status strings cross the anonymous child pipe.
using System;
using System.Threading.Tasks;
using Windows.Devices.Bluetooth;
using Windows.Devices.Radios;
using Windows.Security.Authorization.AppCapabilityAccess;

internal static class DockAccess {
    internal static string Permission(AppCapabilityAccessStatus state){
        switch(state){
            case AppCapabilityAccessStatus.Allowed:return "ALLOWED";
            case AppCapabilityAccessStatus.DeniedBySystem:return "DENIED_SYSTEM";
            case AppCapabilityAccessStatus.DeniedByUser:return "DENIED_USER";
            case AppCapabilityAccessStatus.UserPromptRequired:return "PROMPT";
            default:return "UNKNOWN";
        }
    }
    internal static string RadioStatus(RadioState state,bool classic){
        switch(state){
            case RadioState.Disabled:return "DISABLED";
            case RadioState.Off:return "OFF";
            case RadioState.On:return classic?"READY":"NO_CLASSIC";
            default:return "UNKNOWN";
        }
    }
    static string Microphone(){
        try {
            var capability=AppCapability.Create("microphone");
            if(capability!=null)return Permission(capability.CheckAccess());
        } catch(Exception) { }
        return "UNKNOWN";
    }
    static async Task<string> Bluetooth(){
        try {
            var adapter=await BluetoothAdapter.GetDefaultAsync();
            if(adapter==null)return "MISSING";
            var radio=await adapter.GetRadioAsync();
            if(radio!=null && radio.Kind==RadioKind.Bluetooth)
                return RadioStatus(radio.State,adapter.IsClassicSupported);
        } catch(Exception) { }
        return "UNKNOWN";
    }
    static string Done(Task<string> read){
        return read.Status==TaskStatus.RanToCompletion?read.Result:"UNKNOWN";
    }
    internal static int Show(){
        Task<string> mic=Task.Run((Func<string>)Microphone);
        Task<string> radio=Task.Run((Func<Task<string>>)Bluetooth);
        try { Task.WaitAll(new Task[]{mic,radio},4100); } catch(AggregateException) { }
        Console.WriteLine("ORBIT_SETUP_V1 "+Done(radio)+" "+Done(mic));
        return 0;
    }
    internal static bool SelfTest(){
        return Permission(AppCapabilityAccessStatus.Allowed)=="ALLOWED"
            && Permission(AppCapabilityAccessStatus.DeniedBySystem)=="DENIED_SYSTEM"
            && Permission(AppCapabilityAccessStatus.DeniedByUser)=="DENIED_USER"
            && Permission(AppCapabilityAccessStatus.UserPromptRequired)=="PROMPT"
            && Permission(AppCapabilityAccessStatus.NotDeclaredByApp)=="UNKNOWN"
            && Permission((AppCapabilityAccessStatus)149)=="UNKNOWN"
            && RadioStatus(RadioState.On,true)=="READY"
            && RadioStatus(RadioState.Off,false)=="OFF"
            && RadioStatus(RadioState.Disabled,true)=="DISABLED"
            && RadioStatus(RadioState.On,false)=="NO_CLASSIC"
            && RadioStatus((RadioState)149,true)=="UNKNOWN"
            && Done(new TaskCompletionSource<string>().Task)=="UNKNOWN";
    }
}
