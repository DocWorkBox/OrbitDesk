// One foreground selection at a time. The web view receives only a display
// suffix and a random, one-use ticket. All OS identifiers stay in native RAM.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Map=System.Collections.Generic.Dictionary<string,object>;

internal sealed class SpeakerRow {
    internal string Id,Name;
    internal object Handle {get;set;}
    internal bool Present,Paired,Available,Audio,Render;
    internal int Major;
    internal string Suffix {
        get {
            var match=Regex.Match(Name??"",@"\A小米手环多功能桌搭([0-9A-F]{4})\z");
            return match.Success?match.Groups[1].Value:null;
        }
    }
    internal bool Eligible {
        get{return !String.IsNullOrEmpty(Id) && Suffix!=null && Present && !Paired &&
            Available && Major==4 && Audio && Render;}
    }
}

internal interface ISpeakerRadio {
    Task<SpeakerRow[]> List(bool paired);
    Task<SpeakerRow> Refresh(string id);
    Task<string> Pair(SpeakerRow row);
    string[] Defaults();
    Task Pause();
}

internal sealed class SpeakerFlow {
    readonly ISpeakerRadio radio;
    readonly Func<long> tick;
    readonly Func<bool> active;
    readonly Dictionary<string,SpeakerRow> pending=new Dictionary<string,SpeakerRow>();
    long issued;
    bool running;

    internal SpeakerFlow(ISpeakerRadio api,Func<long> milliseconds,Func<bool> foreground) {
        radio=api;tick=milliseconds;active=foreground;
    }
    internal void Clear(){pending.Clear();}
    internal void Expire(){if(!Fresh())Clear();}
    bool Fresh(){long age=tick()-issued;return age>=0 && age<90000;}
    static Map Error(string code){return new Map{{"ok",false},{"error",code}};}
    static string Routes(string[] before,string[] after){
        if(before==null || after==null || before.Length==0 || before.Length!=after.Length)return "unknown";
        return before.SequenceEqual(after,StringComparer.OrdinalIgnoreCase)?"stable":"changed";
    }
    string[] Baseline(){try{return radio.Defaults();}catch{return null;}}
    public async Task<Map> Discover(){
        if(running || !active())return Error("CANCELLED");
        running=true;Clear();
        try{
            var nearby=await radio.List(false);
            var paired=await radio.List(true);
            if(!active())return Error("CANCELLED");
            var groups=nearby.Where(x=>x!=null && x.Suffix!=null && !x.Paired)
                .GroupBy(x=>x.Suffix).OrderBy(g=>g.Key,StringComparer.Ordinal).ToArray();
            if(groups.Length>32)return Error("DOCK_SEARCH");
            var view=new List<Map>();
            foreach(var group in groups){
                var candidate=group.First();
                bool seen=paired.Any(x=>x.Paired && x.Suffix==group.Key);
                string state=seen?"paired":group.Count()!=1?"duplicate":candidate.Eligible?"available":"incomplete";
                var row=new Map{{"suffix",group.Key},{"state",state}};
                if(state=="available"){
                    string key=Guid.NewGuid().ToString("N");
                    pending.Add(key,candidate);row["ticket"]=key;
                }
                view.Add(row);
            }
            issued=tick();
            return new Map{{"ok",true},{"choices",view.ToArray()}};
        } catch {Clear();return Error("DOCK_SEARCH");}
        finally {running=false;}
    }

    public async Task<Map> Pair(string ticket,Func<string,bool> confirm){
        if(running)return Error("BUSY");
        SpeakerRow original;
        bool known=pending.TryGetValue(ticket??"",out original);
        Clear(); // Even a cancellation or failure cannot be replayed.
        if(!active() || !known || !Fresh() || !original.Eligible)return Error("DOCK_OFFER");
        running=true;
        bool dispatched=false;
        try{
            string suffix=original.Suffix;
            if(!confirm(suffix))return Error("CANCELLED");
            if(!Fresh() || !active())return Error("DOCK_OFFER");
            var paired=await radio.List(true);
            if(paired.Any(x=>x.Paired && x.Suffix==suffix))return Error("DOCK_RECORDED");
            var row=await radio.Refresh(original.Id);
            if(row==null || !row.Eligible || row.Id!=original.Id || row.Suffix!=suffix || !Fresh() || !active())
                return Error("DOCK_OFFER");
            var before=Baseline();
            if(!active() || !Fresh())return Error("DOCK_OFFER");
            dispatched=true;
            string status=await radio.Pair(row);
            if(status=="PairingCanceled" || status=="RejectedByHandler")return Error("CANCELLED");
            if(status=="AuthenticationFailure" || status=="AuthenticationTimeout" ||
               status=="AuthenticationNotAllowed" || status=="AccessDenied")return Error("DOCK_PAIR_REJECTED");
            if(status!="Paired" && status!="AlreadyPaired")return Error("DOCK_PAIR_UNCERTAIN");
            // Do not turn a successful dispatch into a claim of working audio.
            for(int i=0;i<4;i++){
                await radio.Pause();
                var list=await radio.List(true);
                var saved=list.Where(x=>x.Paired && x.Suffix==suffix).ToArray();
                if(saved.Length>1)return Error("DOCK_PAIR_UNCERTAIN");
                if(saved.Length==1 && saved[0].Id==original.Id){
                    return new Map{{"ok",true},{"paired",true},{"suffix",suffix},
                                   {"defaults",Routes(before,Baseline())}};
                }
            }
            return Error("DOCK_PAIR_UNCERTAIN");
        } catch {return Error(dispatched?"DOCK_PAIR_UNCERTAIN":"DOCK_SEARCH");}
        finally {running=false;}
    }
}
