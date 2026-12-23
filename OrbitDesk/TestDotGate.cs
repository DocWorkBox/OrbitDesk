using System;
using System.Collections.Generic;
using System.Threading.Tasks;

class TestDotGate {
    static int count;
    static void Test(bool ok){
        ++count;if(!ok)throw new Exception("Assertion "+count);
    }
    class Page {
        public long now=100, epoch=1;
        public string data="PRESENT";
        public string problem;
        public int activated, clicks, checks, waiting, stops, parks, drains;
        public bool failDrop, failStop;
        public bool failed, suppress, race, cross;
        public TaskCompletionSource<bool> blocker;
        public string changes="";
        public readonly DotMediaGate gate;
        public Page(){gate=new DotMediaGate(Apply,Execute,()=>epoch,()=>now);}
        public Task Apply(bool enable){
            changes+=enable?"+":"-";
            if(!enable && failDrop)throw new InvalidOperationException();
            if(enable && failed)throw new InvalidOperationException();
            if(enable && race)++epoch;
            if(enable && blocker!=null)return blocker.Task;
            return Task.FromResult(true);
        }
        public Task<string> Execute(string cmd){
            switch(cmd){
              case "CHECK":
                checks++;
                if(cross)++epoch;
                return Task.FromResult(data);
              case "PREPARE":
                activated++;
                return Task.FromResult(suppress?"NO_DOT_CALL":"PREPARING");
              case "PROBE":
                if(waiting-->0)return Task.FromResult("BUSY");
                return Task.FromResult(problem??"READY");
              case "DIAL":
                ++clicks;
                return Task.FromResult(problem??"DIALING");
              case "LIVE":return Task.FromResult(problem??"CALL_UI");
              case "PARK":++parks;return Task.FromResult("ENDED");
              case "PARKED":++drains;return Task.FromResult(failStop?"FAILED":drains>1?"CLEAN":"BUSY");
              case "STOP":++stops;return Task.FromResult(failStop?"HOST_ERROR":"ENDED");
              default:throw new Exception("Unexpected command");
            }
        }
        public async Task Open(){
            await gate.Initialize();
            Test(changes=="-" && !gate.Granted);
            Test(await gate.Command("STANDBY")=="CHECKING");
            Test(!gate.Selected);
            now+=300;
            Test(await gate.Command("STANDBY")=="READY");
            Test(gate.Selected && !gate.Granted && checks==2 && activated==0 && changes=="-");
        }
        public async Task Prepare(){
            await Open();
            Test(await gate.Command("PREPARE")=="PREPARING");
            Test(checks==3 && changes=="-+" && gate.Granted && activated==1);
        }
        public async Task Ready(){
            await Prepare();
            Test(await gate.Command("PROBE")=="READY" && gate.Granted);
        }
    }
    static async Task Verify(){
        var nav=new DotNavigation();
        foreach(string tls in new[]{"CertificateExpired","CertificateCommonNameIsIncorrect","CertificateRevoked","CertificateIsInvalid","ClientCertificateContainsErrors"}){
            nav.Start(302);nav.Complete(302,false,true,0,tls);
            Test(nav.Untrusted && !nav.Retryable && !nav.Loaded);
            nav.Start(303);Test(!nav.Untrusted);
            nav.Complete(302,false,true,0,tls);Test(!nav.Untrusted);
            nav.Complete(303,true,true,200,"Unknown");Test(nav.Loaded && !nav.Untrusted);
            nav.Invalidate();
        }
        Test(!nav.Loaded && !nav.Retryable);
        nav.Start(18);nav.Start(19);
        nav.Complete(18,true,true,200,"Unknown");
        Test(!nav.Loaded && !nav.Retryable);
        nav.Complete(19,false,true,0,"Disconnected");
        Test(!nav.Loaded && nav.Retryable);
        nav.Complete(19,true,true,200,"Unknown");
        Test(!nav.Loaded && nav.Retryable);
        nav.Start(20);nav.Start(20); // redirects keep the same navigation ID
        Test(!nav.Loaded && !nav.Retryable);
        nav.Complete(20,true,true,200,"Unknown");
        nav.Complete(19,false,true,0,"ConnectionReset");
        Test(nav.Loaded && !nav.Retryable);
        foreach(string error in new[]{"OperationCanceled","ValidAuthenticationCredentialsRequired",
                         "CertificateExpired","Unknown","UnexpectedError","Timeout ","Other"}){
            nav.Start(21);nav.Complete(21,false,true,0,error);
            Test(!nav.Loaded && !nav.Retryable);
        }
        foreach(string error in new[]{"Timeout","Disconnected","ConnectionReset","CannotConnect","HostNameNotResolved"}){
            nav.Start(22);nav.Complete(22,false,true,0,error);
            Test(!nav.Loaded && nav.Retryable);
            nav.Start(23);nav.Complete(23,false,false,0,error);
            Test(!nav.Loaded && !nav.Retryable);
            foreach(var code in new[]{200,401,403,429,503}){
                nav.Start(24);nav.Complete(24,false,true,code,error);
                Test(!nav.Loaded && !nav.Retryable);
            }
        }
        nav.Start(25);nav.Complete(25,true,false,200,"Unknown");
        Test(!nav.Loaded && !nav.Retryable);
        nav.Start(26);nav.Invalidate();nav.Complete(26,true,true,200,"Unknown");
        Test(!nav.Loaded && !nav.Retryable);
        Page r=new Page();await r.Open();
        r.now+=1800000;
        var idle=await r.gate.RenewIdle();
        Test(idle!=null && !idle.Selected && !idle.Granted && r.changes=="--" && r.clicks==0);
        Test(await r.gate.Command("PREPARE")=="INVALID_STATE");
        Test(await idle.Command("STANDBY")=="CHECKING");
        r.now+=250;
        Test(await idle.Command("STANDBY")=="READY");
        Test(!idle.Granted && r.clicks==0 && r.activated==0);
        await idle.Close();
        r=new Page();await r.Prepare();
        Test(await r.gate.RenewIdle()==null && !r.gate.Granted && r.changes=="-+-");
        foreach(var mode in new[]{"cross","loss","stale","initial","refuse"}){
            r=new Page();
            if(mode=="initial")await r.gate.Initialize();
            else await r.Open();
            if(mode=="cross")r.cross=true;
            if(mode=="loss")r.data="AMBIGUOUS";
            if(mode=="stale")r.epoch++;
            if(mode=="refuse")r.failDrop=true;
            Test(await r.gate.RenewIdle()==null && !r.gate.Granted && r.clicks==0 && r.activated==0);
        }

        Page p=new Page();
        await p.gate.Initialize();
        p.epoch=-1;
        Test(await p.gate.Command("STANDBY")=="NOT_LOADED" && p.checks==0);
        p.epoch=1;
        Test(await p.gate.Command("STANDBY")=="CHECKING");
        p.now+=30;
        Test(await p.gate.Command("STANDBY")=="CHECKING");
        p.now+=300;
        ++p.epoch;
        Test(await p.gate.Command("STANDBY")=="CHECKING");
        p.data="AMBIGUOUS";p.now+=300;
        Test(await p.gate.Command("STANDBY")=="AMBIGUOUS");
        p.data="PRESENT";p.now+=300;
        Test(await p.gate.Command("STANDBY")=="CHECKING");
        p.cross=true;p.now+=300;
        Test(await p.gate.Command("STANDBY")=="DIFFERENT_PAGE" && !p.gate.Selected);
        await p.gate.Close();
        Test(p.changes=="-" && p.activated==0 && p.clicks==0);
        foreach(string action in new[]{"PREPARE","PROBE","DIAL","LIVE","ALWAYS"}){
            p=new Page();await p.gate.Initialize();
            Test(await p.gate.Command(action)=="INVALID_STATE");
            Test(p.changes=="-" && p.clicks==0 && !p.gate.Granted);
        }
        p=new Page();await p.Open();++p.epoch;
        Test(await p.gate.Command("PREPARE")=="DIFFERENT_PAGE");
        Test(p.changes=="-" && p.activated==0);
        foreach(string bad in new[]{"IN_USE","NO_DOT_CALL","AMBIGUOUS","NOT_LOADED","READY"}){
            p=new Page();await p.Open();p.data=bad;
            Test(await p.gate.Command("PREPARE")!="PREPARING");
            Test(!p.gate.Granted && p.changes=="-" && p.activated==0);
        }
        p=new Page();await p.Open();p.race=true;
        Test(await p.gate.Command("PREPARE")=="DIFFERENT_PAGE" && !p.gate.Granted);
        Test(p.changes=="-+-" && p.activated==0);
        p=new Page();await p.Open();p.failed=true;
        Test(await p.gate.Command("PREPARE")=="HOST_ERROR");
        Test(p.changes=="-+-" && p.activated==0 && !p.gate.Granted);
        p=new Page();await p.Open();p.blocker=new TaskCompletionSource<bool>();
        Task<string> pending=p.gate.Command("PREPARE");
        Test(!pending.IsCompleted && !p.gate.Granted && p.changes=="-+");
        Task closed=p.gate.Close();
        Test(!closed.IsCompleted);
        p.blocker.SetResult(true);
        await closed;
        Test(await pending!="PREPARING");
        Test(!p.gate.Granted && p.changes=="-+-" && p.activated==0);
        p=new Page();await p.Open();p.suppress=true;
        Test(await p.gate.Command("PREPARE")=="NO_DOT_CALL" && p.changes=="-+-");
        foreach(string action in new[]{"PREPARE","STANDBY","DIAL","LIVE","ALWAYS"}){
            p=new Page();await p.Prepare();
            Test(await p.gate.Command(action)=="INVALID_STATE");
            Test(p.changes=="-+-" && p.clicks==0 && !p.gate.Granted);
        }
        p=new Page();await p.Prepare();p.waiting=1;
        Test(await p.gate.Command("PROBE")=="BUSY");
        p.problem="DOCK_HIDDEN_ABSENT";
        Test(await p.gate.Command("PROBE")=="DOCK_HIDDEN_ABSENT");
        Test(p.changes=="-+-" && p.clicks==0 && !p.gate.Granted);
        p=new Page();await p.Ready();p.now+=5100;
        Test(await p.gate.Command("DIAL")=="STALE");
        Test(p.clicks==0 && p.changes=="-+-");
        p=new Page();await p.Ready();++p.epoch;
        Test(await p.gate.Command("DIAL")=="DIFFERENT_PAGE");
        Test(p.clicks==0 && p.changes=="-+-");
        p=new Page();await p.Ready();
        p.problem="NO_DOT_CALL";
        Test(await p.gate.Command("DIAL")=="NO_DOT_CALL");
        Test(!p.gate.Granted && p.changes=="-+-");
        p=new Page();await p.Ready();
        Test(await p.gate.Command("DIAL")=="DIALING");
        p.now+=8000;
        Test(await p.gate.Command("LIVE")=="CALL_UI");
        p.problem="MEDIA_LOST";
        Test(await p.gate.Command("LIVE")=="MEDIA_LOST");
        Test(p.changes=="-+-" && !p.gate.Granted);
        Test(await p.gate.Command("DIAL")=="INVALID_STATE" && p.clicks==1);
        p=new Page();await p.Ready();
        Test(await p.gate.Command("DIAL")=="DIALING");
        Test(await p.gate.Command("DIAL")=="INVALID_STATE" && p.clicks==1);
        Test(p.changes=="-+-");
        p=new Page();await p.Ready();await p.gate.Close();await p.gate.Close();
        Test(p.changes=="-+-" && !p.gate.Granted && p.clicks==0);
        // A clean return can keep the view, never its microphone grant or activation.
        p=new Page(); await p.Ready();
        Test(await p.gate.Command("DIAL")=="DIALING");
        p.problem="RETURNED";
        Test(await p.gate.Command("LIVE")=="DIALING");
        p.problem=null;
        Test(await p.gate.Command("LIVE")=="CALL_UI");
        p.problem="RETURNED";
        Test(await p.gate.Command("LIVE")=="RETURNED");
        DotMediaGate next=await p.gate.HandBack();
        Test(next!=null && !p.gate.Granted && !next.Granted && !next.Selected &&
             p.changes=="-+--" && p.clicks==1 && p.stops==1);
        Test(await p.gate.Command("DIAL")=="INVALID_STATE" && p.clicks==1);
        Test(await next.Command("STANDBY")=="CHECKING");
        p.now+=230;
        Test(await next.Command("STANDBY")=="READY" && !next.Granted);
        p.problem=null;
        Test(await next.Command("PREPARE")=="PREPARING" && next.Granted);
        Test(await next.Command("PROBE")=="READY");
        Test(await next.Command("DIAL")=="DIALING" && p.clicks==2);
        await next.Close();
        Test(!next.Granted && p.changes=="-+--+-");
        foreach(var parked in new[]{"ok","drain-failure","active","late"}){
            p=new Page();await p.Ready();
            Test(await p.gate.Command("DIAL")=="DIALING");
            Test(await p.gate.Command("LIVE")=="CALL_UI");
            if(parked!="active"){
                p.problem="RETURNED";Test(await p.gate.Command("LIVE")=="RETURNED");
            }
            p.failStop=parked=="drain-failure";
            p.cross=parked=="late";
            var after=await p.gate.HandBack(true);
            Test((after!=null)==(parked=="ok"));
            Test(!p.gate.Granted && p.clicks==1 && p.stops+p.parks==1);
            Test(p.parks==(parked=="active"?0:1));
            if(after!=null){
                Test(!after.Granted && !after.Selected && p.drains==2);
                await after.Close();
            }
        }
        foreach(string mode in new[]{"still-live","lost","new-page","revocation","broken-stop","wrong-name","no-ui","repeat"}){
            p=new Page();await p.Ready();
            Test(await p.gate.Command("DIAL")=="DIALING");
            if(mode!="no-ui")Test(await p.gate.Command("LIVE")=="CALL_UI");
            if(mode!="still-live"){
                p.problem="RETURNED";
                Test(await p.gate.Command("LIVE")==(mode=="no-ui"?"DIALING":"RETURNED"));
            }
            if(mode=="lost"){p.problem="MIC";Test(await p.gate.Command("LIVE")=="MIC");}
            if(mode=="new-page")p.cross=true;
            if(mode=="revocation")p.failDrop=true;
            if(mode=="wrong-name")p.data="NO_DOT_CALL";
            if(mode=="broken-stop")p.failStop=true;
            if(mode=="repeat"){
                next=await p.gate.HandBack();Test(next!=null);await next.Close();
            }
            Test((await p.gate.HandBack())==null && !p.gate.Granted && p.clicks==1);
        }
    }
    public static void Main(){
        Verify().GetAwaiter().GetResult();
        Console.WriteLine("Dot gate PASS "+count);
    }
}
