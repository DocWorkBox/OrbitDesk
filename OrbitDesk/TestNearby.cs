using System;
using System.Collections.Generic;
using System.Threading;
using Map=System.Collections.Generic.Dictionary<string,object>;

internal static class TestNearby {
    static int tests;
    static void Check(bool ok,string what) {
        if(!ok)throw new Exception(what);
        tests++;
    }
    static readonly DateTimeOffset T=new DateTimeOffset(2026,1,3,12,0,0,TimeSpan.Zero);
    static string Single(string suffix,string name) {
        var s=new NearbyNames(suffix,T);
        s.Accept(T.AddSeconds(1),T.AddSeconds(2),name);
        return s.Read();
    }
    static Map Status(string suffix,bool link,bool on,string state) {
        return new Map{{"ok",true},{"band",new Map{{"link",new Map{{"running",link}}}}},
           {"dock",new Map{{"suffix",suffix}}},{"voice",new Map{{"running",on},{"fresh",true},{"state",state},{"panel_only",false}}}};
    }
    public static int Main() {
        foreach(string name in new[]{"小米手环9 NFC版","Xiaomi Smart Band 9 NFC 01af","MI BAND 9 NFC","小米手环 9NFC-87AB","N66NFC"})
            Check(Single(null,name)=="nfc","nfc");
        foreach(string name in new[]{"Xiaomi Smart Band 9 01af","小米手环 9","MI BAND 9","N66","Smart Band 9_CAFe"})
            Check(Single(null,name)=="band9","band9");
        foreach(string name in new string[]{null,"","Xiaomi Smart Band 9 Pro","小米手环9 Pro NFC","Mi Band 9 Active","手环",
            "Xiaomi Band 90","Band9","Band 9 Pro 1234","N66-123","小米手环多功能桌搭9FC1",
            "小米手环9 NFC版\n","N66\t","小米手环9\u202enfc","小米手环9\u0000NFC",new String('a',129),"Xiaomi Smart Band 9 XXzz",
            "Link 小米手环9 NFC","小米手环9 NFC-1234任意文字"})
            Check(Single(null,name)=="none","excluded");
        Check(Single("00F2","小米手环 多功能桌搭 00F2")=="dock","exact");
        Check(Single("00F2","多功能桌搭00f2")=="dock","hex");
        foreach(string name in new[]{"小米手环 9 NFC","多功能桌搭00F1","多功能桌搭00F21","小米多功能桌搭00F2",
            "多功能桌搭00F2\n","前缀多功能桌搭00F2","多功能桌搭0 0F2","多功能桌搭00F2 suffix"})
            Check(Single("00F2",name)=="none","other speaker");
        foreach(string invalid in new[]{"","00f2","00F22","000Z","0000\n","0000\0"}) {
            bool refused=false;
            try { new NearbyNames(invalid,T); } catch(ArgumentException) {refused=true;}
            Check(refused,"untrusted suffix");
        }
        // The public FE95 header is an optional hint even when no name is sent.
        for(int i=0;i<256;i++){
            byte flags=(byte)i;
            uint len=7U+((flags&16)==0?0U:6U)+((flags&32)==0?0U:1U);
            Check(NearbyNames.MatchHeader(0xfe95,flags,17576,len)==2,"N66 NFC");
            Check(NearbyNames.MatchHeader(0xfe95,flags,17575,len)==1,"N66 CN");
            Check(NearbyNames.MatchHeader(0xfe95,flags,17992,len)==1,"ceramic");
            Check(NearbyNames.MatchHeader(0xfe95,flags,17576,len-1)==0,"short record");
            Check(NearbyNames.MatchHeader(0xfe95,flags,17576,256)==0,"long record");
            Check(NearbyNames.MatchHeader(0xfee0,flags,17576,len)==0,"other service");
            Check(NearbyNames.MatchHeader(0xfe95,flags,0,len)==0,"other product");
        }
        var product=new NearbyNames(null,T);
        product.AcceptProduct(T.AddTicks(-1),T,2);
        product.AcceptProduct(T.AddSeconds(1),T,2);
        product.AcceptProduct(T,T.AddSeconds(11),2);
        product.AcceptProduct(T,T,3);
        Check(product.Outcome()=="quiet","bad observations");
        product.AcceptProduct(T,T,1);
        Check(product.Outcome()=="band9pid","product only");
        product.AcceptProduct(T,T,2);
        product.AcceptProduct(T,T,1);
        product.Accept(T,T,"MI BAND 9");
        Check(product.Outcome()=="nfcpid","best product hint");
        var dockOnly=new NearbyNames("ABCD",T);
        dockOnly.AcceptProduct(T,T,2);
        Check(dockOnly.Outcome()=="quiet","no model hints for audio");
        var seen=new NearbyNames(null,T);
        seen.Accept(T.AddTicks(-1),T,"小米手环9");
        seen.Accept(T.AddSeconds(1),T,"小米手环9");
        seen.Accept(T.AddSeconds(20),T.AddSeconds(21),"小米手环9");
        Check(seen.Read()=="none","stale or future");
        Check(seen.Outcome()=="quiet","no fresh events");
        seen.Accept(T.AddMilliseconds(1),T.AddMilliseconds(200),null);
        Check(seen.Outcome()=="none","fresh unnamed event");
        seen.Accept(T.AddSeconds(1),T.AddSeconds(2),"小米手环9");
        seen.Accept(T.AddSeconds(1),T.AddSeconds(2),"小米手环9");
        Check(seen.Read()=="band9","duplicate packets");
        Check(seen.Outcome()=="band9","fresh name");
        seen.Accept(T.AddSeconds(1),T.AddSeconds(2),"小米手环9 NFC");
        seen.Accept(T.AddSeconds(1),T.AddSeconds(2),"小米手环9");
        Check(seen.Read()=="nfc","nfc label takes precedence, never identity");
        Check(NearbyProbe.CanScan(Status(null,false,false,"OFF"),null),"unbound band");
        Check(!NearbyProbe.CanScan(Status("9FC1",false,true,"DOCK_OFFLINE"),"0001"),"wrong suffix");
        Check(!NearbyProbe.CanScan(Status("9FC1",false,true,"DOCK_OFFLINE"),"9FC1\n"),"invalid suffix");
        Check(NearbyProbe.CanScan(Status("9FC1",false,true,"DOCK_OFFLINE"),"9FC1"),"selected speaker");
        Check(!NearbyProbe.CanScan(Status("9FC1",true,true,"DOCK_OFFLINE"),null),"active band");
        Check(!NearbyProbe.CanScan(Status("9FC1",false,true,"DIALING"),"9FC1"),"active call");
        Check(!NearbyProbe.CanScan(Status("9FC1",false,true,"unknown"),null),"not idle");
        var old=Status("9FC1",false,true,"LOCAL_KEYWORD");
        ((Map)old["voice"])["fresh"]=false;
        Check(!NearbyProbe.CanScan(old,null),"stale");
        Check(!NearbyProbe.CanScan(new Map(),null),"broken");
        var c=new CancellationTokenSource();
        c.Cancel();
        Check(NearbyProbe.Run(null,c.Token)=="cancelled","pre-cancel");
        Console.WriteLine("OK nearby tests "+tests);
        return 0;
    }
}
