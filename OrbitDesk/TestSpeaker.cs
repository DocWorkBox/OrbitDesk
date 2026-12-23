// In-memory fake only. No Windows discovery, UI, microphone or pairing.
using System;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using Map=System.Collections.Generic.Dictionary<string,object>;

static class TestSpeaker {
    static int count;
    static long now;
    static bool foreground;
    static void Check(bool ok){if(!ok)throw new Exception("Pairing check "+(count+1));count++;}
    static SpeakerRow Example(string id="PRIVATE-DEVICE",string label="小米手环多功能桌搭9A2B") {
        return new SpeakerRow {Id=id,Name=label,Available=true,Present=true,Audio=true,Render=true,Major=4};
    }
    sealed class Fake : ISpeakerRadio {
        public SpeakerRow[] items={Example()},previous={};
        public SpeakerRow fresh=Example();
        public int pairs,confirm,lists;
        public bool consent=true,save=true,change,broken;
        public string status="Paired";
        public Task<SpeakerRow[]> List(bool paired){
            lists++;
            if(broken && pairs>0)throw new InvalidOperationException("PRIVATE QUERY");
            if(paired && save && pairs>0){
                var r=Example();r.Paired=true;r.Available=false;
                return Task.FromResult(new[]{r});
            }
            return Task.FromResult(paired?previous:items);
        }
        public Task<SpeakerRow> Refresh(string id){
            Check(id=="PRIVATE-DEVICE");
            return Task.FromResult(fresh);
        }
        public Task<string> Pair(SpeakerRow row){
            Check(row==fresh && confirm==1 && foreground);
            pairs++;
            if(status=="throw")throw new InvalidOperationException("PRIVATE KEY");
            return Task.FromResult(status);
        }
        public string[] Defaults(){return new[]{"PRIVATE OUTPUT",change && pairs>0?"CHANGED":"PRIVATE INPUT"};}
        public Task Pause(){now+=400;return Task.FromResult(0);}
        public bool Confirm(string suffix){
            Check(suffix=="9A2B");confirm++;return consent;
        }
    }
    static Map[] Rows(Map view){return (Map[])view["choices"];}
    static string Text(Map row,string k){return row.ContainsKey(k)?row[k] as string:null;}
    static string Checked(Map envelope){
        var raw=new JavaScriptSerializer().Serialize(envelope);
        Check(!raw.Contains("PRIVATE") && !raw.Contains("CHANGED-DEVICE"));
        return raw;
    }
    static SpeakerFlow Flow(Fake r){
        now=0;foreground=true;
        return new SpeakerFlow(r,()=>now,()=>foreground);
    }
    static async Task<string> Find(SpeakerFlow flow){
        Map view=await flow.Discover();
        Checked(view);
        var rows=Rows(view);
        Check(rows.Length==1 && Text(rows[0],"suffix")=="9A2B");
        string ticket=Text(rows[0],"ticket");
        Check(ticket!=null && ticket.Length==32);
        return ticket;
    }
    static async Task Run(){
        foreach(string label in new[]{"多功能桌搭9A2B","小米手环多功能桌搭9A2B ","小米手环多功能桌搭9a2b","小米手环多功能桌搭9A2B\n","小米手环多功能桌搭00","小米手环9 NFC","Speaker",null}){
            var r=new Fake{items=new[]{Example("PRIVATE",label)}};
            var choices=Rows(await Flow(r).Discover());
            Check(choices.Length==0 && r.pairs==0);
        }
        foreach(string miss in new[]{"audio","render","major","present","available","paired","id"}){
            var r=new Fake();var raw=r.items[0];
            switch(miss){
                case "audio":raw.Audio=false;break;
                case "render":raw.Render=false;break;
                case "major":raw.Major=2;break;
                case "present":raw.Present=false;break;
                case "available":raw.Available=false;break;
                case "paired":raw.Paired=true;break;
                case "id":raw.Id="";break;
            }
            var rows=Rows(await Flow(r).Discover());
            Check(rows.Length==0 || Text(rows[0],"ticket")==null);
        }
        foreach(bool duplicate in new[]{false,true}){
            var r=new Fake();
            if(duplicate)r.items=new[]{Example(),Example("PRIVATE OTHER")};
            else {r.previous=new[]{Example("PRIVATE OLD")};r.previous[0].Paired=true;}
            var view=await Flow(r).Discover();
            Checked(view);
            Check(Rows(view).Length==1 && Text(Rows(view)[0],"ticket")==null);
            Check(Text(Rows(view)[0],"state")== (duplicate?"duplicate":"paired"));
        }
        foreach(string kind in new[]{"wrong","expired","cancel","new","background","changed","name","present","newPair","reuse","rollback"}){
            var r=new Fake();var flow=Flow(r);string token=await Find(flow);
            switch(kind){
                case "wrong":token="X";break;
                case "expired":now=90001;break;
                case "rollback":now=-1;break;
                case "cancel":r.consent=false;break;
                case "new":await Find(flow);break;
                case "background":foreground=false;break;
                case "changed":r.fresh=Example("CHANGED-DEVICE");break;
                case "name":r.fresh=Example("PRIVATE-DEVICE","小米手环多功能桌搭9A2C");break;
                case "present":r.fresh.Present=false;break;
                case "newPair":r.previous=new[]{Example("NEW")};r.previous[0].Paired=true;break;
                case "reuse":flow.Clear();break;
            }
            var reply=await flow.Pair(token,r.Confirm);
            Checked(reply);Check(false.Equals(reply["ok"]) && r.pairs==0);
            var second=await flow.Pair(token,r.Confirm);
            Check(false.Equals(second["ok"]) && r.pairs==0);
        }
        foreach(string kind in new[]{"Paired","AlreadyPaired","AuthenticationTimeout","PairingCanceled","throw","lost","change","lookup"}){
            var r=new Fake();var flow=Flow(r);string token=await Find(flow);
            if(kind=="lost")r.save=false;
            else if(kind=="lookup")r.broken=true;
            else if(kind=="change")r.change=true;
            else r.status=kind;
            var reply=await flow.Pair(token,r.Confirm);Checked(reply);
            Check(r.pairs==1 && r.confirm==1);
            if(kind=="Paired" || kind=="AlreadyPaired" || kind=="change"){
                Check(true.Equals(reply["ok"]) && Text(reply,"suffix")=="9A2B");
                Check(Text(reply,"defaults")== (kind=="change"?"changed":"stable"));
            } else {
                Check(false.Equals(reply["ok"]));
                Check(Text(reply,"error")!=null);
            }
            await flow.Pair(token,r.Confirm);Check(r.pairs==1 && r.confirm==1);
        }
    }
    public static int Main(){
        Run().GetAwaiter().GetResult();
        Console.WriteLine("PAIRING_CONTRACT_OK "+count);
        return 0;
    }
}
