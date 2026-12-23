// Common target validation for the isolated Orbit Desk audio workers.
// No device is selected by default. Legacy is for explicit v1/v2 binding migration only.
using System;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Runtime.InteropServices;

internal static class DockTarget {
    public const string Prefix="小米手环多功能桌搭";
    public const string Legacy="8352";
    static readonly bool Packaged=Environment.GetEnvironmentVariable("ORBIT_PACKAGED")=="1";
    public static readonly string Suffix=Environment.GetEnvironmentVariable("ORBIT_DOCK_SUFFIX")??"[unconfigured]";
    public static readonly string Pin=Environment.GetEnvironmentVariable("ORBIT_DOCK_PIN")??"";
    public static string Label { get { return Prefix+(Valid?Suffix:"[unconfigured]"); } }
    public static bool Valid {
        get {return Packaged && ValidSuffix(Suffix) && Regex.IsMatch(Pin,@"\A[0-9a-f]{32}\z");}
    }
    public static bool ValidSuffix(string suffix) {
        return suffix!=null && Regex.IsMatch(suffix,@"\A[0-9A-F]{4}\z");
    }
    public static string Extract(string candidate) {
        if(String.IsNullOrEmpty(candidate) || !candidate.StartsWith(Prefix,StringComparison.Ordinal))return null;
        var s=candidate.Substring(Prefix.Length);
        return ValidSuffix(s)?s:null;
    }
    public static bool Matches(string label,string target,bool capture) {
        if(Extract(target)==null)return false;
        if(String.IsNullOrWhiteSpace(label))return false;
        string x=Regex.Replace(label.Normalize(NormalizationForm.FormKC),@"\s+","").ToUpperInvariant();
        string[] names=capture
            ?new[]{"麦克风","耳机","头戴式耳机","耳麦","耳机麦克风","耳机式麦克风","MICROPHONE","HEADSET","HEADSETMICROPHONE"}
            :new[]{"耳机","扬声器","头戴式耳机","立体声","耳麦","HEADPHONES","HEADSET","SPEAKERS"};
        foreach(string tail in new[]{"","HANDS-FREE","HANDS-FREEAGAUDIO","免提","HANDSFREE","STEREO"}) {
            if(capture && tail=="STEREO")continue;
            string full=target+tail;
            if(x==full)return true;
            foreach(string name in names)if(x==name+"("+full+")")return true;
        }
        return false;
    }

    internal static bool TestLabels() {
        string lab=Valid?Label:Prefix+"01AF";
        return Matches("扬声器（"+lab.Replace("手环多","手环 多")+"）",lab,false)
            && Matches("Headphones ("+lab+" Stereo)",lab,false)
            && Matches("耳机式麦克风 ("+lab+" Hands-Free AG Audio)",lab,true)
            && !Matches("耳机式麦克风 ("+lab+"2)",lab,true)
            && !Matches("仿"+lab,lab,false) && !Matches("麦克风 (Realtek)",lab,true);
    }

    public static string Stamp(Guid container) {
        if(container==Guid.Empty)throw new ArgumentException();
        using(var sha=SHA256.Create()){
            byte[] digest=sha.ComputeHash(Encoding.ASCII.GetBytes("orbit-dock/v1/"+container.ToString("D")));
            return BitConverter.ToString(digest,0,16).Replace("-","").ToLowerInvariant();
        }
    }
    public static bool Same(Guid container) {
        return Valid && container!=Guid.Empty && Pin==Stamp(container);
    }
    public static void Check(ushort type,IntPtr value) {
        Guid container=Guid.Empty;
        if(type==72 && value!=IntPtr.Zero)container=(Guid)Marshal.PtrToStructure(value,typeof(Guid));
        else if(type==31 && value!=IntPtr.Zero)Guid.TryParse(Marshal.PtrToStringUni(value),out container);
        if(!Same(container))throw new InvalidOperationException("DOCK_CHANGED");
    }
    public static bool Test(){
        Guid g=new Guid("12345678-1234-5678-90ab-123456789abc");
        return Extract(Prefix+"123A")=="123A" && Extract(Prefix+"0832")=="0832"
            && Extract("仿"+Prefix+"123A")==null && Extract(Prefix+"123a")==null
            && Extract(Prefix+"1234\n")==null && Extract(Prefix+"12345")==null
            && Extract("Realtek")==null && !Same(Guid.Empty)
            && Stamp(g).Length==32 && Stamp(g)==Stamp(g) && Stamp(g)!=Stamp(new Guid("12345678-1234-5678-90ab-123456789abd"));
    }
}
