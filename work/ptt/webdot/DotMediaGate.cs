using System;
using System.Threading.Tasks;

// Top-level navigations can overlap. A late completion must never authorize
// or restart a newer document. No URL, response body or browser error is saved.
sealed class DotNavigation {
    ulong? pending;
    internal bool Loaded {get;private set;}
    internal bool Retryable {get;private set;}
    internal bool Untrusted {get;private set;}
    internal void Invalidate(){pending=null;Loaded=false;Retryable=false;Untrusted=false;}
    internal void Start(ulong id){Invalidate();pending=id;}
    // Reload is asynchronous. Exclude the spent page even in the interval
    // before NavigationStarting fires. An old completion cannot unlock it.
    internal void RefreshAfterCall(Action reload) {
        if(!Loaded || pending.HasValue)throw new InvalidOperationException();
        Invalidate();
        reload();
    }
    internal void Complete(ulong id,bool success,bool allowed,int status,string error){
        if(!pending.HasValue || pending.Value!=id)return;
        pending=null;
        if(!allowed)return;
        if(success){Loaded=true;return;}
        if(status!=0)return;
        switch(error){
          case "CertificateCommonNameIsIncorrect":case "CertificateExpired":case "CertificateIsInvalid":
          case "CertificateRevoked":case "ClientCertificateContainsErrors":Untrusted=true;break;
          case "Timeout":case "Disconnected":case "CannotConnect":
          case "ConnectionReset":case "HostNameNotResolved":Retryable=true;break;
        }
    }
}

// Owned by one Forms UI thread, including continuations. Only a private child
// pipe enters Command. The page itself cannot request PREPARE. Standby checks
// the bound header twice without a microphone grant or media enumeration.
sealed class DotMediaGate {
    readonly Func<bool,Task> permit;
    readonly Func<string,Task<string>> script;
    readonly Func<long> revision, millis;
    long match=-1, matchAt, selected=-1, activatedAt;
    bool initialized, attempted, granted, ready, live, closing, pending, sawUI, returned;
    Task operation=Task.FromResult(true), closed;
    internal DotMediaGate(Func<bool,Task> permission,Func<string,Task<string>> execute,
                          Func<long> currentRevision,Func<long> now){
        permit=permission;script=execute;revision=currentRevision;millis=now;
    }
    internal bool Granted { get {return granted && !closing && Same();} }
    internal bool Selected { get {return !closing && selected>=0;} }
    bool Same(){return Selected && revision()==selected;}
    bool Expired(){long ms=millis()-activatedAt;return !live && (ms<0 || ms>5000);}
    internal async Task Initialize(){
        if(initialized || closing)throw new InvalidOperationException();
        // This resets only the dedicated Dot profile, before any navigation.
        operation=permit(false);
        await operation;
        initialized=!closing;
    }
    async Task Drop(Task last){
        try{await last;}catch{}
        if(attempted)await permit(false);
    }
    internal Task Close(){
        if(closed!=null)return closed;
        closing=true;granted=ready=live=false;
        // Serialize reset after an in-flight grant even when the form closes.
        return closed=Drop(operation);
    }
    // A timed input rotation may retain an idle document. A spent, pending,
    // or previously activated gate is never eligible for this shortcut.
    internal async Task<DotMediaGate> RenewIdle(){
        bool reuse=initialized && !closing && !pending && !attempted && !live && !granted && Same();
        long old=selected;
        try{
            await Close();
            if(!reuse || old<0 || revision()!=old)return null;
            if(await script("CHECK")!="PRESENT" || revision()!=old)return null;
            var next=new DotMediaGate(permit,script,revision,millis);
            await next.Initialize();
            if(revision()!=old){await next.Close();return null;}
            return next;
        }catch{return null;}
    }
    // This object is always spent. A new one may use only the same verified
    // document after it has released capture, the old grant has been revoked,
    // and the idle header has been observed again. A fresh trigger is required.
    internal async Task<DotMediaGate> HandBack(bool park=false){
        bool reuse=!pending && !closing && live && returned && sawUI && Granted;
        long old=selected;
        if(closing){try{await Close();}catch{}return null;}
        var revoke=Close();
        try{
            var stop=script(reuse && park?"PARK":"STOP");
            await Task.WhenAll(revoke,stop);
            if(!reuse || stop.Result!="ENDED" || old<0 || revision()!=old)return null;
            if(park){
                // Return only when the graph is silent and all input tracks are gone.
                for(int n=0;;n++){
                    var state=await script("PARKED");
                    if(revision()!=old)return null;
                    if(state=="CLEAN")break;
                    if(state!="BUSY" || n>=9)return null;
                    await Task.Delay(25);
                }
            }
            if(await script("CHECK")!="PRESENT" || revision()!=old)return null;
            var next=new DotMediaGate(permit,script,revision,millis);
            await next.Initialize();
            if(revision()!=old){await next.Close();return null;}
            return next;
        }catch{}
        try{await revoke;}catch{}
        return null;
    }
    async Task<string> End(string outcome){
        try{await Close();return outcome;}catch{return "HOST_ERROR";}
    }
    static string HeaderError(string result){
        switch(result){
          case "NO_DOT_CALL":case "AMBIGUOUS":case "IN_USE":case "DIFFERENT_PAGE":
          case "NOT_LOADED":case "INVALID_NAME":case "MEDIA_UNAVAILABLE":return result;
          default:return "INVALID_STATE";
        }
    }
    async Task<string> Header(){
        long origin=revision();
        if(origin<0){match=-1;return "NOT_LOADED";}
        string result=await script("CHECK");
        if(closing || origin!=revision()){match=-1;return "DIFFERENT_PAGE";}
        if(result!="PRESENT"){match=-1;return HeaderError(result);}
        long now=millis();
        if(match!=origin || now-matchAt<0 || now-matchAt>3000){
            match=origin;matchAt=now;return "CHECKING";
        }
        if(now-matchAt<200)return "CHECKING";
        selected=origin;
        return "READY";
    }
    async Task<string> Invoke(string action){
        if(!initialized || closing)return await End("INVALID_STATE");
        if(!Selected){
            if(action=="STANDBY")return await Header();
            return await End("INVALID_STATE");
        }
        if(!Same())return await End("DIFFERENT_PAGE");
        if(!attempted){
            if(action!="PREPARE")return await End("INVALID_STATE");
            activatedAt=millis();
            string identity=await script("CHECK");
            if(!Same())return await End("DIFFERENT_PAGE");
            if(identity!="PRESENT")return await End(HeaderError(identity));
            if(Expired())return await End("STALE");
            attempted=true;
            operation=permit(true);
            await operation;
            if(!Same())return await End("DIFFERENT_PAGE");
            if(Expired())return await End("STALE");
            granted=true;
        }else{
            if(!granted || action!=(live?"LIVE":ready?"DIAL":"PROBE"))
                return await End("INVALID_STATE");
            if(Expired())return await End("STALE");
        }
        string result=await script(action);
        if(!Same())return await End("DIFFERENT_PAGE");
        switch(action){
          case "PREPARE":if(result=="PREPARING")return result;break;
          case "PROBE":
            if(result=="BUSY")return result;
            if(result=="READY"){ready=true;return result;}
            break;
          case "DIAL":if(result=="DIALING"){live=true;return result;}break;
          case "LIVE":
                if(result=="CALL_UI")sawUI=true;
                returned=result=="RETURNED" && sawUI;
                if(result=="RETURNED")return returned?"RETURNED":"DIALING";
                if(result=="DIALING" || result=="MIC" || result=="CALL_UI")return result;
                break;
        }
        if(result=="RETURNED" || result=="READY" || result=="PREPARING" || result=="DIALING" || result=="MIC" ||
           result=="CALL_UI" || result=="BUSY" || result=="PRESENT")result="INVALID_STATE";
        return await End(result);
    }
    internal async Task<string> Command(string action){
        if(pending)return await End("INVALID_STATE");
        pending=true;
        try{
            try{return await Invoke(action);}catch{}
            return await End("HOST_ERROR");
        }finally{pending=false;}
    }
}
