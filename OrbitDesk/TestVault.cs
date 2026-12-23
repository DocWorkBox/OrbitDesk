// No network, UI or real account data. All files are under a new test folder.
using System;
using System.IO;
using System.Text;
using System.Security.Cryptography;
using Map=System.Collections.Generic.Dictionary<string,object>;

static class TestVault {
    static void Require(bool ok,string what) { if(!ok)throw new Exception(what); }
    static void Refused(Action f,string what) {
        bool denied=false;
        try{f();}catch(ArgumentException){denied=true;}catch(CryptographicException){denied=true;}
        catch(InvalidDataException){denied=true;}catch(IOException){denied=true;}
        Require(denied,what);
    }
    static int Main(string[] args){
        if(args.Length>0 && (args.Length!=1 || args[0]!="--synthetic"))return 2;
        var launch=new Map{{"running",true},{"route","direct"},{"state","LINKED"}};
        var result=new Map{{"ok",true},{"authenticated",true},{"installed",true},{"link",launch}};
        foreach(var phase in new[]{"LINKED","SENT","ACK","STARTING","ERROR","RECOVERING","OFF"}){
            launch["state"]=phase;
            Require(BandVault.DirectStart(result)==(phase=="LINKED" || phase=="ACK" || phase=="SENT"),"phase "+phase);
        }
        launch["state"]="ACK";
        foreach(var k in new[]{"ok","installed","authenticated","link"}){
            var bad=new Map(result);bad.Remove(k);
            Require(!BandVault.DirectStart(bad),"missing "+k);
            bad[k]=1;
            Require(!BandVault.DirectStart(bad),"wrong type "+k);
        }
        launch["route"]="phone";
        Require(!BandVault.DirectStart(result),"phone consent must not grant direct access");
        launch["route"]="direct";launch["running"]=false;
        Require(!BandVault.DirectStart(result),"inactive link");
        Require(!BandVault.DirectStart(null),"missing response");
        var home=Path.Combine(Path.GetTempPath(),"orbit-test-"+Guid.NewGuid().ToString("N"));
        string a="0123456789abcdef",b="abcdef0123456789";
        string entry=Guid.NewGuid().ToString("N"),next=Guid.NewGuid().ToString("N");
        var vault=new BandVault(home,home);
        Require(!vault.Has(a),"empty");
        Require(!vault.SaveAfterCheck(a,entry,false,true),"one-time consent");
        Require(!vault.SaveAfterCheck(a,entry,true,false),"unverified");
        Require(!Directory.Exists(home),"no pre-authorization writes");
        Refused(()=>vault.SaveAfterCheck("../../x",entry,true,true),"path escape");
        Refused(()=>vault.SaveAfterCheck(a,"bad",true,true),"bad value");
        Require(vault.SaveAfterCheck(a,entry,true,true),"save");
        Require(vault.Has(a) && !vault.Has(b) && vault.Read(a)==entry,"user round-trip");
        Require(vault.SingleReady()==a && vault.Ready(a),"one verified profile");
        Require(vault.Preference(a)==null,"verification alone is not consent to run");
        vault.Preference(a,"follow");
        Require(vault.Preference(a)=="follow","follow successful direct session");
        vault.Preference(a,"wait");
        Require(vault.Preference(a)=="wait","preserve observe only option");
        vault.Preference(a,"off");
        Require(vault.Preference(a)=="off","owner opt-out");
        Refused(()=>vault.Preference(a,"upgrade"),"not an installer");
        Refused(()=>vault.Preference(b,"follow"),"no unknown target");
        Require(BandRecovery.Allow("direct",false,"error","BAND_DIAL_TIMEOUT",false),"late device confirmation");
        Require(BandRecovery.Allow("direct",false,"error","RECEIPT_LOST",false),"missing receipt");
        Require(BandRecovery.Allow("direct",false,"error","BAND_DIAL_FAILED",false),"offline before login");
        foreach(string reason in new[]{"DISCONNECTED","TRANSPORT_ERROR"}){
            Require(BandRecovery.Allow("direct",false,"error",reason,false,true),"radio dropout");
            Require(!BandRecovery.Allow("direct",false,"error",reason,false),"mid-login failure");
        }
        Require(BandRecovery.Allow("direct",false,"hide","",false),"unexpected hide");
        Require(!BandRecovery.Allow("direct",false,"hide","",true),"observe mode");
        foreach(var reason in new[]{"exit","input_closed","not_returned","hidden_again","no_new_frames","cooldown"})
            Require(!BandRecovery.Allow("direct",false,reason,"",false),"explicit exit/guard "+reason);
        foreach(var reason in new[]{"AUTH_REJECTED","AUTH_FAILED","LINK_TIMEOUT","SAVED_AUTH_UNAVAILABLE","NOT_INSTALLED","APP_IDENTITY_MISMATCH","DEVICE_CHANGED","NO_APP_RECEIPT"})
            Require(!BandRecovery.Allow("direct",false,"error",reason,false),"no second login or write "+reason);
        Require(!BandRecovery.Allow("phone",false,"error","RECEIPT_LOST",false),"relay");
        Require(!BandRecovery.Allow("direct",true,"error","RECEIPT_LOST",false),"live already");
        Require(BandRecovery.Delay(0)==4 && BandRecovery.Delay(1)>4 && BandRecovery.Delay(20)==180,"backoff");
        var stepper=new BandRecovery();
        var activity=new Map{{"state","ACK"},{"route","direct"},{"handoff",new string('a',88)}};
        Require(stepper.Next(activity,null,0,100)=="learn","first live receipt starts tracking");
        stepper.Learned(activity);
        Require(stepper.Next(activity,"follow",0,8000)=="wait","no duplicate tracking or link");
        var stopped=new Map{{"state","OFF"},{"route","direct"},{"end","exit"}};
        Require(stepper.Next(stopped,"follow",90,90000)=="wait","no restart after owner exit");
        stopped["end"]="hide";
        Require(stepper.Next(stopped,"follow",12,93000)=="wait","hide grace period");
        Require(stepper.Next(stopped,"wait",30,96000)=="wait","owner selected observe only");
        Require(stepper.Next(stopped,"follow",30,99000)=="resume","back after unexpected hide");
        var lost=new Map{{"state","ERROR"},{"route","direct"},{"end","error"},{"error","DISCONNECTED"},{"ack",4}};
        Require(stepper.Next(lost,"off",20,100000)=="wait","auto disabled");
        Require(stepper.Next(lost,null,20,100000)=="wait","unconfirmed target");
        Require(stepper.Next(lost,"follow",0.5,100000)=="wait","teardown grace");
        Require(stepper.Next(lost,"follow",1.2,100000)=="resume","fast first reconnect after a receipt");
        Require(BandRecovery.SameAttempt(lost,new Map(lost),false),"retry same failure");
        var changed=new Map(lost);changed["end"]="exit";
        Require(!BandRecovery.SameAttempt(lost,changed,false),"never resume after deliberate leave");
        changed=new Map(lost);changed["state"]="ACK";
        Require(!BandRecovery.SameAttempt(lost,changed,false),"an in-flight manual connection wins");
        changed=new Map(lost);changed["handoff"]=new string('e',88);
        Require(!BandRecovery.SameAttempt(lost,changed,false),"changed session");
        var beat=new Map{{"route","direct"},{"state","SENT"},{"ack",0},{"frames",4}};
        var signal=BandRecovery.Signal(beat);
        beat["state"]="ACK";beat["ack"]=1;beat["version"]=19;
        Require(signal!=BandRecovery.Signal(beat),"first ACK wakes desktop");
        signal=BandRecovery.Signal(beat);
        beat["ack"]=66;beat["frames"]=763;beat["last_event"]="beat";
        Require(signal==BandRecovery.Signal(beat),"do not poll per heartbeat");
        beat["gesture_seq"]=68;
        Require(signal!=BandRecovery.Signal(beat),"notify on shake");
        signal=BandRecovery.Signal(beat);
        beat["state"]="SENT";
        Require(signal==BandRecovery.Signal(beat),"no refresh per face command");
        beat["state"]="ACK";beat["version"]=20;
        Require(signal!=BandRecovery.Signal(beat),"version update");
        signal=BandRecovery.Signal(beat);
        beat["last_event"]="hide";
        Require(signal!=BandRecovery.Signal(beat),"hidden page");
        Require(stepper.Next(lost,"follow",6,104000)=="resume","lost connection");
        stepper.Result(false,104000);
        Require(stepper.Next(lost,"follow",9,113000)=="wait","first retry paced");
        Require(stepper.Next(lost,"follow",15,119000)=="resume","second attempt");
        stepper.Result(false,119000);
        Require(stepper.Next(lost,"follow",44,163000)=="wait","backoff grows");
        Require(stepper.Next(lost,"follow",45,164000)=="resume","third attempt");
        stepper.Result(true,164000);
        activity["handoff"]=new string('b',88);
        Require(stepper.Next(activity,"follow",0,165000)=="learn","new live receipt");
        Require(stepper.Next(lost,"follow",4,169000)=="resume","success resets delay");
        Require(stepper.Next(activity,"follow",30,171000)=="wait","do not disturb an active link");
        Require(stepper.Next(activity,"follow",55,198000)=="resume","stale process needs live lock check");
        lost["error"]="AUTH_REJECTED";
        Require(stepper.Next(lost,"follow",90,230000)=="wait","do not loop on rejected device");
        File.Delete(Path.Combine(home,a+".resume"));
        File.WriteAllText(Path.Combine(home,b+".pending"),"");
        Require(vault.SingleReady()==null && !vault.Ready(b),"pending profile must not be resumed");
        File.Delete(Path.Combine(home,b+".pending"));
        string[] files=Directory.GetFiles(home);
        Require(files.Length==1,"unexpected extra file");
        var enc=File.ReadAllBytes(files[0]);
        Require(!Encoding.ASCII.GetString(enc).Contains(entry),"plaintext");
        Require(!vault.SaveAfterCheck(a,next,true,false) && vault.Read(a)==entry,"preserve valid grant");
        Require(vault.SaveAfterCheck(a,next,true,true) && vault.Read(a)==next,"atomic replace");
        vault.SaveAfterCheck(b,next,true,true);
        Require(vault.SingleReady()==null,"do not guess between two bands");
        var copy=Array.Find(Directory.GetFiles(home),path=>path!=files[0]);
        File.WriteAllBytes(copy,enc);
        Refused(()=>vault.Read(b),"cross-device replay");
        File.WriteAllBytes(copy,new byte[9000]);
        Refused(()=>vault.Read(b),"oversized blob");
        var motionA=Path.Combine(home,"gesture-"+a+".json");
        var motionB=Path.Combine(home,"gesture-"+b+".json");
        File.WriteAllText(motionA,"{}");File.WriteAllText(motionB,"{}");
        vault.Forget(b);
        Require(File.Exists(motionA) && !File.Exists(motionB),"remove only this device motion");
        Require(vault.Has(a) && !vault.Has(b),"remove only selected");
        vault.Preference(a,"follow");
        vault.Forget(a);vault.Forget(a);
        Require(!File.Exists(motionA),"forget clears gesture settings");
        Require(!File.Exists(Path.Combine(home,a+".resume")),"forget also clears preference");
        string addr="020000000009";
        string device=BandVault.Identifier(0x020000000009L);
        Require(device=="a3797f56b5aac020","stable Windows and Python identity");
        if(args.Length==1){
            var data=Convert.FromBase64String(Console.ReadLine()??"");
            Require(data.Length>80 && data.Length<=4096,"only synthetic receipt");
            File.WriteAllBytes(Path.Combine(home,device+".pending"),data);
            var synthetic="000102030405060708090a0b0c0d0e0f."+addr+"."+new string('c',32);
            Require(vault.Pending(device) && vault.Read(device)==synthetic,"Python stage to desktop");
            Require(!vault.Complete(device,false) && vault.Complete(device,true),"receipt promotion");
            Require(vault.Read(device)==synthetic,"verified synthetic profile");
            vault.Forget(device);
        }
        string profile=entry+"."+addr;
        Require(vault.SaveAfterCheck(device,profile,true,true),"save contact");
        Require(vault.Read(device)==profile,"return direct contact");
        Refused(()=>vault.SaveAfterCheck(a,profile,true,true),"wrong device");
        Refused(()=>vault.SaveAfterCheck(device,profile+".",true,true),"empty companion");
        Refused(()=>vault.SaveAfterCheck(device,profile+"."+entry+".x",true,true),"trailing field");
        var rows=vault.Devices(new object[0]);
        Require(rows.Count==1 && true.Equals(rows[0]["saved_only"]) && true.Equals(rows[0]["saved"]),"saved selection");
        Require(!rows[0].ContainsKey("address") && !rows[0].ContainsKey("auth_key"),"address hidden");
        var cache=new Map{{"device_id",device},{"connected",true}};
        rows=vault.Devices(new object[]{cache});
        Require(rows.Count==1 && !rows[0].ContainsKey("saved_only") && true.Equals(rows[0]["connected"]),"active precedence");
        vault.Forget(device);
        string provisional=profile+"."+next;
        var staged=ProtectedData.Protect(Encoding.ASCII.GetBytes(provisional),
            Encoding.ASCII.GetBytes("OrbitDesk/Band/N66/v1/"+device),DataProtectionScope.CurrentUser);
        File.WriteAllBytes(Path.Combine(home,device+".pending"),staged);
        Require(vault.Has(device) && vault.Pending(device),"receipt protected");
        Require(vault.Read(device)==provisional,"read receipt");
        Refused(()=>vault.SaveAfterCheck(device,entry,true,true),"no silent receipt replacement");
        Require(!vault.Complete(device,false) && vault.Pending(device),"incomplete stays pending");
        Require(vault.Complete(device,true) && !vault.Pending(device) && vault.Has(device),"commit after verification");
        Require(vault.Read(device)==provisional,"complete profile");
        vault.Forget(device);
        File.WriteAllBytes(Path.Combine(home,device+".pending"),staged);
        vault.Forget(device);
        Require(!vault.Has(device),"remove provisional");
        Directory.Delete(home,false);
        Console.WriteLine("PASS local opt-in, per-device DPAPI, replacement, rejection and forget");
        return 0;
    }
}
