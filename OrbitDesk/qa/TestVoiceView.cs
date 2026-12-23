// Offline UI regression. Real WebView2, synthetic statuses only. This project
// cannot load a Dot account, access a microphone, or issue a worker command.
using System;
using System.Drawing;
using System.Diagnostics;
using System.Collections.Generic;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.IO;
using System.Web.Script.Serialization;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Web.WebView2.Core;
using Map = System.Collections.Generic.Dictionary<string,object>;

sealed class TestVoiceView:Form {
    const string Home="https://orbit-view.invalid/index.html";
    static readonly string Root=AppDomain.CurrentDomain.BaseDirectory;
    static readonly string Marker=Path.Combine(Root,"test-indicator.json");
    static readonly string[] Stage={"DOCK_OFFLINE","LOCAL_KEYWORD","DIALING","MIC_ONLY","DUPLEX","LISTENING",
        "SPEAKING","RELEASING","HIDE","RECOVERING","RESUMED","EXPIRED"};
    static readonly string[] Titles={"桌搭音频离线","可以唤醒 Dot","正在联系 Dot","等待双向音频","正在确认通话",
        "Dot 通话中","Dot 通话中","正在结束通话","桌宠已隐藏","正在恢复桌宠","可以唤醒 Dot","等待状态更新"};
    readonly JavaScriptSerializer json=new JavaScriptSerializer();
    readonly WebView2 browser=new WebView2();
    readonly Timer timeout=new Timer { Interval=68000 };
    int current;
    int result=1;
    int pulses,probes,reviews,nearby;
    static readonly string[] Hints={"ENDING","SIMILAR",null,null};
    static readonly string[] Fragments={"最后两个字","易混短语","普通未识别","普通已识别"};
    bool failed,optionalBridge;
    int bandStep=-1,scans;
    object BandSample(int id,bool inquiry) {
        string change=!inquiry?null:bandStep==1?"updated":bandStep==2?"new":null;
        var first=new {device_id="098765432110aaaa",name="小米手环 9 NFC",paired=false,connected=false,scan_change=change};
        var other=new {device_id="abcdef0123bbbbbb",name="小米手环 9 NFC",paired=false,connected=false};
        object[] shown=bandStep==2?new object[]{other,first}:bandStep==3?new object[]{other}:
            bandStep==4?new object[]{}:new object[]{first};
        return new {
            id=id,ok=true,appVersion="模拟",
            band=new {devices=shown,link=new {running=false}},
            desktopOnly=!optionalBridge,phoneKit=optionalBridge,bandKit=true,
            voice=new {bound=false,running=false,fresh=false,state="OFF"},
            dock=new {online=false,safe=false,mic="missing",speaker="missing"},
            settings=new {autostart=false,keyword="你好星眸",key="none"}
        };
    }
    // The first paint uses the normal startup status. Later states reach the
    // web page through the same file metadata observer as the desktop build.
    object Sample(int id,int i) {
        bool online=i!=0;
        bool check=i==Stage.Length;
        string alias=check?"OFF":i==4?"LISTENING":i>=8?"LOCAL_KEYWORD":Stage[i];
        var timing=new Map();
        if(i>=2)timing["dial"]=40;
        if(i>=3)timing["capture"]=220;
        if(i>=4)timing["duplex"]=410;
        if(i>=5)timing["ui"]=610;
        if(i>=6)timing["signal"]=1400;
        if(i>=8){timing["finish"]=3600;timing["result"]="ENDED";}
        return new {
            id=id,ok=true,appVersion="模拟",
            band=new {devices=new object[0], link=new {running=!check,fresh=!check,route=i==1?"direct":"phone",
                power=i==1?new {percent=68,charge="charging"}:null,power_age=8,
                version=13,advancing=true,state=i==9?"RECOVERING":"ACK",
                last_event=i==8||i==9?"hide":"beat",light="held",ack=42+i,frames=544+i*11}},
            voice=new {bound=true,running=!check,fresh=i!=11,state=alias,web=online&&!check,hits=i>=2?1:0,
                setup=new {page=3764,ready=4321},
                attempt=timing,last_trigger=i>=2?"KEYWORD":null,call_ui_and_audio=i>=6,
                duplex=i>=4?1:0, output_signal=i>=6?1:0},
            dock=new {suffix="1234",online=online,safe=online,mic=online?"ready":"missing",speaker=online?"ready":"missing",
                battery=83,usb=new {state="present",age=180}},
            settings=new {autostart=false,keyword=check?"你好星星":"你好星眸",nearWord=check?"你好星球":null,key="none"}
        };
    }
    async void Message(object sender,CoreWebView2WebMessageReceivedEventArgs e) {
        try{
            var web=browser.CoreWebView2;
            if(e.Source!=Home || web.Source!=Home)throw new InvalidOperationException();
            var data=json.Deserialize<Map>(e.WebMessageAsJson);
            if(bandStep>=0){
                string action=(string)data["action"];
                if(action=="checkAccess" && bandStep==5 && diagnostics<4){
                    string[] radio={"READY","OFF","DISABLED","unknown"};
                    string[] mic={"ALLOWED","DENIED_USER","DENIED_SYSTEM","invalid"};
                    var request=new {id=(int)data["id"],ok=true,radio=radio[diagnostics],mic=mic[diagnostics]};
                    diagnostics++;
                    await Task.Delay(80);
                    if(!IsDisposed && web.Source==Home)web.PostWebMessageAsJson(json.Serialize(request));
                    return;
                }
                bool inquiry=action=="scan";
                if(action!="status" && (!inquiry || bandStep!=scans+1 || scans>=2))
                    throw new InvalidOperationException();
                if(inquiry)scans++;
                var reply=BandSample((int)data["id"],inquiry);
                await Task.Delay(40);
                if(!IsDisposed && web.Source==Home)web.PostWebMessageAsJson(json.Serialize(reply));
                return;
            }
            if((string)data["action"]=="nearby" && current==Stage.Length && nearby<2){
                Map args=(Map)data["args"];
                if(nearby==0?args.Count!=1 || (string)args["target"]!="band":
                    args.Count!=2 || (string)args["target"]!="dock" || (string)args["suffix"]!="1234")throw new InvalidOperationException();
                string answer=nearby++==0?"band9":"dock";
                await Task.Delay(100);
                if(!IsDisposed && web.Source==Home)web.PostWebMessageAsJson(json.Serialize(new {id=(int)data["id"],ok=true,result=answer}));
                return;
            }
            if((string)data["action"]=="dockHistory" && current==Stage.Length && reviews==0){
                var target=(Map)data["args"];
                if(target.Count!=1 || (string)target["suffix"]!="1234")throw new InvalidOperationException();
                reviews++;
                web.PostWebMessageAsJson(json.Serialize(new {id=(int)data["id"],ok=true,result="found",
                    count=3,limited=false,episodes=new object[]{
                      new {age_s=600,spread_ms=280,before_s=831,first="speaker",back_ms=306106,usb_offset_s=129},
                      new {age_s=18790,spread_ms=1800,before_s=48021,first="mic",back_ms=4450302},
                      new {age_s=85632,spread_ms=0,before_s=582,first="same",back_ms=920}
                    }}));
                return;
            }
            if((string)data["action"]=="testWord" && current==Stage.Length && probes<Hints.Length){
                // This host has no worker or audio bridge. Reply with a fixed
                // local fixture only after checking the request from our UI.
                var input=(Map)data["args"];
                if(input.Count!=2 || (string)input["keyword"]!="你好星星" ||
                    (string)input["nearWord"]!="你好星球")throw new InvalidOperationException();
                int n=probes++;
                web.PostWebMessageAsJson("{\"event\":\"wordReady\"}");
                await Task.Delay(100);
                web.PostWebMessageAsJson(json.Serialize(new {id=(int)data["id"],ok=true,
                    detected=n==Hints.Length-1,alternate=n==2,hint=Hints[n]}));
                return;
            }
            if((string)data["action"]!="status")throw new InvalidOperationException();
            var sample=Sample((int)data["id"],current);
            await Task.Delay(150);
            if(!IsDisposed && web.Source==Home)web.PostWebMessageAsJson(json.Serialize(sample));
        }catch{failed=true;}
    }
    async Task Require(CoreWebView2 web,string expression){
        var time=Stopwatch.StartNew();
        while(!failed && time.ElapsedMilliseconds<4200){
            if(await web.ExecuteScriptAsync(expression)=="true")return;
            await Task.Delay(40);
        }
        throw new InvalidOperationException("Local sample did not render");
    }
    async Task WordSamples(CoreWebView2 web){
        current=Stage.Length;
        File.WriteAllText(Marker,"{}");
        await Require(web,"document.getElementById('keyword').value==='你好星星' && "+
            "!document.getElementById('test-word').disabled");
        // Dispatch only inside the invisible local test document.
        await web.ExecuteScriptAsync("document.querySelector('button[data-page=keys]').click()");
        for(int n=0;n<Hints.Length;n++){
            await web.ExecuteScriptAsync("document.getElementById('test-word').click()");
            await Require(web,"(function(){const t=id=>document.getElementById(id);"+
                "const r=t('word-result');return !t('keys').hidden && !t('test-word').disabled &&"+
                "!t('test-word').hidden && r.textContent.includes("+json.Serialize(Fragments[n])+")"+
                " && r.textContent.includes("+json.Serialize(n==2?"严格已识别":"严格未识别")+")"+
                " && r.dataset.tone==="+json.Serialize(n==3?"ok":"warn")+
                " && t('main').scrollWidth<=t('main').clientWidth+2"+
                " && document.documentElement.scrollWidth<=innerWidth+2"+
                " && r.parentNode.scrollWidth<=r.parentNode.clientWidth+2;})()");
            if(probes!=n+1 || failed)throw new InvalidOperationException();
            if(n<2 || n==3){
                await web.ExecuteScriptAsync("document.getElementById('word-result').scrollIntoView({block:'center',behavior:'instant'})");
                await Task.Delay(250);
                using(var f=new FileStream(Path.Combine(Root,(Hints[n]??"COMPARE")+".png"),FileMode.CreateNew,FileAccess.Write))
                    await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
            }
        }
        Console.WriteLine("LOCAL_HINT_OK "+probes);
    }
    async Task NearbySample(CoreWebView2 web){
        await web.ExecuteScriptAsync("document.querySelector('[data-page=devices]').click()");
        foreach(string target in new[]{"band","dock"}){
            string id="nearby-"+target;
            string marker=target=="band"?"无法确认 NFC":"尾号 1234";
            string title=target=="band"?"手环广播示例 · 模拟信号":"桌搭广播示例 · 模拟信号";
            await Require(web,"!document.getElementById('"+id+"').disabled");
            await web.ExecuteScriptAsync("document.getElementById('page-title').textContent="+json.Serialize(title)+
               ";document.getElementById('notice').hidden=true;document.getElementById('"+id+"').click()");
            await Require(web,"(()=>{const g=x=>document.getElementById(x),r=g('"+id+"-result');"+
                "return !r.hidden && r.textContent.includes("+json.Serialize(marker)+") && !g('"+id+"').disabled"+
                " && g('install').disabled && g('check-band').disabled && g('open-band').disabled"+
                " && r.scrollWidth<=r.clientWidth+2 && g('main').scrollWidth<=g('main').clientWidth+2})()");
            await web.ExecuteScriptAsync("(()=>{const r=document.getElementById('"+id+"-result');r.prepend('模拟示例 · ');r.scrollIntoView({block:'center',behavior:'instant'});})()");
            await Task.Delay(200);
            await Require(web,"(()=>{const r=document.getElementById('"+id+"-result').getBoundingClientRect();return r.top>0&&r.bottom<=innerHeight+1})()");
            using(var f=new FileStream(Path.Combine(Root,id+".png"),FileMode.CreateNew,FileAccess.Write))
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
        }
        await web.ExecuteScriptAsync("document.querySelector('[data-page=voice]').click()");
        if(nearby!=2 || failed)throw new InvalidOperationException();
        Console.WriteLine("NEARBY_OK 2 real_devices=0");
    }
    async Task ReviewSample(CoreWebView2 web){
        if(reviews!=0 || current!=Stage.Length)throw new InvalidOperationException();
        await web.ExecuteScriptAsync("document.querySelector('[data-page=overview]').click()");
        await Require(web,"document.getElementById('voice-badge').textContent==='待机未开启' && !document.getElementById('home-band-battery').textContent.includes('%')");
        await Require(web,"document.getElementById('band-badge').textContent==='待查找' && document.getElementById('band-detail').textContent.includes('单独连接')");
        await web.ExecuteScriptAsync("document.getElementById('band-jump').scrollIntoView({block:'center',behavior:'instant'})");
        await Task.Delay(260);
        using(var f=new FileStream(Path.Combine(Root,"separate-links.png"),FileMode.CreateNew,FileAccess.Write))
            await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
        await web.ExecuteScriptAsync("document.getElementById('band-jump').click()");
        await Require(web,"(()=>{let a=document.getElementById('direct-settings').getBoundingClientRect();return a.width>0&&a.bottom<innerHeight&&a.top>=0;})()");
        await web.ExecuteScriptAsync("document.querySelector('[data-page=devices]').click()");
        await Require(web,"!document.getElementById('dock-history').disabled && document.getElementById('dock-history-result').hidden");
        await Require(web,"document.getElementById('dock-battery').textContent==='83%' && document.getElementById('dock-recovery').textContent.includes('未开启')");
        await web.ExecuteScriptAsync("document.getElementById('dock-battery').scrollIntoView({block:'center',behavior:'instant'})");
        await Task.Delay(260);
        using(var f=new FileStream(Path.Combine(Root,"power.png"),FileMode.CreateNew,FileAccess.Write))
            await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
        await web.ExecuteScriptAsync("document.getElementById('dock-history').click()");
        await Require(web,"(()=>{const g=id=>document.getElementById(id),h=g('dock-history-result');"+
           "return !h.hidden && !g('dock-history').disabled && g('dock-history-rows').children.length===3"+
           "&& h.innerText.includes('3 次') && h.innerText.includes('此前双向可用 13 分 51 秒') && h.innerText.includes('1 小时') && h.innerText.includes('约 129 秒后')"+
           "&& h.scrollWidth<=h.clientWidth+1 && Array.from(h.querySelectorAll('li,span,strong')).every(n=>n.clientWidth>=30 && n.scrollWidth<=n.clientWidth+2)})()");
        await web.ExecuteScriptAsync("document.getElementById('dock-history-result').scrollIntoView({block:'end',behavior:'instant'})");
        await Task.Delay(240);
        await Require(web,"(()=>{const b=document.getElementById('dock-history-result').getBoundingClientRect();return b.top>=0 && b.bottom<=innerHeight+2 && b.height>80})()");
        using(var f=new FileStream(Path.Combine(Root,"dock-history.png"),FileMode.CreateNew,FileAccess.Write))
            await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
        if(reviews!=1)throw new InvalidOperationException();
        Console.WriteLine("PORT_HISTORY_OK 3 samples, no events read");
    }
    async Task SelectionSamples(CoreWebView2 web) {
        string[] labels={"系统记录","记录已更新","本轮新增","待选择","未发现","系统记录"};
        string[] stages={"cached","updated","multiple","other","missing","restored"};
        bandStep=0;
        await web.ExecuteScriptAsync("document.querySelector('[data-page=devices]').click()");
        await Task.Delay(330);
        for(int i=0;i<labels.Length;i++){
            bandStep=i;
            // The simulated host alone responds, with no Bluetooth API.
            bool inquiry=i==1 || i==2;
            await Require(web,"!document.getElementById('refresh').disabled && !document.getElementById('scan').disabled");
            await web.ExecuteScriptAsync("document.getElementById('"+(inquiry?"scan":"refresh")+"').click()");
            string expected=i==3||i==4?"":"098765432110aaaa";
            string check="(function(){const t=id=>document.getElementById(id);"+
              "return t('pair-state').textContent==="+json.Serialize(labels[i])+
              " && t('device').value==="+json.Serialize(expected)+
              " && t('band-badge').textContent==="+json.Serialize(labels[i])+
              " && t('guide-band-state').textContent==="+json.Serialize(labels[i])+
              " && t('check-band').disabled==="+(i==3||i==4?"true":"false")+
              " && t('quick-band').disabled==="+(i==3||i==4?"true":"false")+
              " && !t('pc-check').hidden && t('phone-bridge').hidden && t('guide-phone').hidden"+
              " && t('guide-mobile-copy').hidden && t('scan-phones').disabled && !t('guide-pc-copy').hidden"+
              " && t('pc-grant').textContent==="+json.Serialize(i==3||i==4?"待选择":"未保存")+
              " && t('pc-receipt').textContent==='未联动'"+
              " && t('open-band').disabled && t('install').disabled && !t('scan').disabled"+
              (i==2?" && t('device').selectedOptions[0].textContent.includes('10AAAA')":"")+
              (i==3?" && !t('device').disabled && t('band-history').disabled":"")+
              " && t('main').scrollWidth<=t('main').clientWidth+2 && document.documentElement.scrollWidth<=innerWidth+2;})()";
            await Require(web,check);
            Console.WriteLine("Band fixture "+stages[i]);
            if(i>3)continue;
            if(inquiry)await Task.Delay(5100);
            await web.ExecuteScriptAsync("document.querySelector('[data-page=overview]').click();document.getElementById('band-jump').click()");
            await Require(web,"(()=>{const t=id=>document.getElementById(id),a=t('direct-settings').getBoundingClientRect();"+
              "return a.width>0 && a.top>=8 && a.bottom<innerHeight && (t('notice').hidden || a.top>t('notice').getBoundingClientRect().bottom);})()");
            await Require(web,check);
            await Task.Delay(320);
            using(var f=new FileStream(Path.Combine(Root,stages[i]+".png"),FileMode.CreateNew,FileAccess.Write))
                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
        }
        await web.ExecuteScriptAsync("document.querySelector('[data-page=overview]').click();document.getElementById('band-jump').click();document.getElementById('pc-recovery').open=true");
        await Require(web,"(()=>{const g=id=>document.getElementById(id),p=g('pc-check');"+
            "return g('pc-recovery').open && p.innerText.includes('下载 App 绑定手环') && p.innerText.includes('保留原绑定')"+
            " && !p.querySelector('input,iframe') && p.scrollWidth<=p.clientWidth+1"+
            " && Array.from(p.querySelectorAll('button,dd,dt,summary,p')).every(n=>!n.clientWidth || n.scrollWidth<=n.clientWidth+2)"+
            " && g('main').scrollWidth<=g('main').clientWidth+2})()");
        await Task.Delay(220);
        using(var f=new FileStream(Path.Combine(Root,"pc-rescue.png"),FileMode.CreateNew,FileAccess.Write))
            await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
        await web.ExecuteScriptAsync("document.getElementById('pc-recovery').open=false");
        Console.WriteLine("PC_DIRECT_OK no live commands");
        optionalBridge=true;
        await web.ExecuteScriptAsync("document.getElementById('refresh').click()");
        await Require(web,"document.getElementById('pc-check').hidden && !document.getElementById('phone-bridge').hidden");
        await web.ExecuteScriptAsync("document.getElementById('phone-from-direct').click()");
        await Task.Delay(450);
        await Require(web,"(()=>{const g=id=>document.getElementById(id),p=g('phone-bridge');"+
            "return p.open && p.innerText.includes('打开小米运动健康') && p.innerText.includes('无须输入设备授权码')"+
            " && !g('save-phone-kit').hidden && !g('save-phone-kit').disabled && g('link-phone').disabled"+
            " && g('phone-kit-note').innerText.includes('公开签名') && g('band-kit-note').innerText.includes('小米的应用安装权限')"+
            " && (g('notice').hidden || p.querySelector('summary').getBoundingClientRect().top>g('notice').getBoundingClientRect().bottom)"+
            " && !p.querySelector('input,iframe') && p.scrollWidth<=p.clientWidth+1"+
            " && Array.from(p.querySelectorAll('select,button,li,summary,p')).every(n=>!n.clientWidth || n.scrollWidth<=n.clientWidth+2)"+
            " && g('main').scrollWidth<=g('main').clientWidth+2})()");
        await web.ExecuteScriptAsync("document.getElementById('phone-bridge').scrollIntoView({block:'start',behavior:'instant'})");
        await Task.Delay(160);
        using(var f=new FileStream(Path.Combine(Root,"mi-fitness.png"),FileMode.CreateNew,FileAccess.Write))
            await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
        await web.ExecuteScriptAsync("document.getElementById('phone-bridge').open=false");
        optionalBridge=false;
        await web.ExecuteScriptAsync("document.getElementById('refresh').click()");
        await Require(web,"!document.getElementById('pc-check').hidden && document.getElementById('phone-bridge').hidden");
        if(scans!=2 || failed)throw new InvalidOperationException();
        Console.WriteLine("SELECTION_VIEW_OK scans="+scans+" states="+labels.Length+" real_devices=0");
    }
    int diagnostics=0;
    async Task GuideSamples(CoreWebView2 web){
        await web.ExecuteScriptAsync("document.querySelector('[data-page=overview]').click()");
        await Require(web,"document.getElementById('hero-action').dataset.go==='guide'");
        await web.ExecuteScriptAsync("document.getElementById('hero-action').click()");
        await Require(web,"document.getElementById('setup-guide').open && !document.getElementById('guide-check').disabled");
        if(diagnostics!=0)throw new InvalidOperationException();
        for(int i=0;i<4;i++){
            string[] radio={"已开启","已关闭","受限","未确认"};
            string[] mic={"已允许","未允许","系统","未确认"};
            await web.ExecuteScriptAsync("document.getElementById('guide-check').click()");
            await Require(web,"(()=>{const g=id=>document.getElementById(id),a=g('setup-guide');"+
                "return g('guide-radio-check').textContent.includes("+json.Serialize(radio[i])+") && "+
                "g('guide-mic-check').textContent.includes("+json.Serialize(mic[i])+") && "+
                "g('guide-check').textContent==='重新检查' && !g('guide-check').disabled && "+
                "g('guide-dot-state').textContent==='待绑定' && g('guide-dock-state').textContent==='待选择' && "+
                "a.scrollWidth<=a.clientWidth+1 && Array.from(a.querySelectorAll('button,.guide-access,.guide-row,span,h3,p'))"+
                ".every(e=>!e.clientWidth||e.scrollWidth<=e.clientWidth+1);})()");
            if(i<2){
                await Task.Delay(160);
                using(var f=new FileStream(Path.Combine(Root,i==0?"allow.png":"denied.png"),FileMode.CreateNew,FileAccess.Write))
                    await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
            }
        }
        await web.ExecuteScriptAsync("document.getElementById('guide-close').click()");
        await Require(web,"!document.getElementById('setup-guide').open");
        if(diagnostics!=4||failed)throw new InvalidOperationException();
        Console.WriteLine("GUIDE_OK "+diagnostics);
    }
    async Task Run(CoreWebView2 web) {
        var latencies=new List<long>();
        for(int i=0;i<Stage.Length;i++) {
            long elapsed=-1;
            int before=pulses;
            var clock=Stopwatch.StartNew();
            current=i;
            if(i>0)File.WriteAllText(Marker,"{}");
            // No clicks or input. Only the app's synthetic status is inspected.
            string check="(function(){const t=id=>document.getElementById(id);"+
              "return t('hero-title').textContent==="+json.Serialize(Titles[i])+
              " && t('link-ack').textContent==='"+(42+i)+"'"+
              " && (t('link-light').textContent==='成功')==="+(i==8||i==9?"false":"true")+
              " && !t('hero-body').textContent.includes('已回复')"+
              " && !t('hero-body').textContent.includes('已回答')"+
              " && t('setup-elapsed').hidden==="+(i==1 || (i>=8 && i<=10)?"false":"true")+
              " && (t('setup-elapsed').hidden || (t('setup-elapsed').textContent.includes('4.32 秒') && "+
              "t('setup-elapsed').textContent.includes('3.76 秒')))"+
              " && t('hero-title').scrollWidth<=t('hero-title').clientWidth+2"+
              " && t('main').scrollWidth<=t('main').clientWidth+2"+
              " && document.documentElement.scrollWidth<=innerWidth+2;})()";
            while(!failed && clock.ElapsedMilliseconds<3700) {
                if(await web.ExecuteScriptAsync(check)=="true" && (i==0 || pulses>before)){
                    elapsed=clock.ElapsedMilliseconds;break;
                }
                await Task.Delay(24);
            }
            Console.WriteLine(Stage[i]+" "+elapsed+" ms");
            if(elapsed<0 || failed){
                Console.WriteLine("Test stopped at "+i);
                result=10+i;
                return;
            }
            if(i>0)latencies.Add(elapsed);
            if(i==1){
                await Require(web,"document.getElementById('home-band-battery').textContent==='68% · 充电中' && "+
                    "document.getElementById('home-dock-battery').textContent==='83%' && "+
                    "document.getElementById('home-dock-source').textContent.includes('Windows') && "+
                    "['band-jump','dock-jump'].every(id=>{const n=document.getElementById(id);return n.scrollWidth<=n.clientWidth+1})");
                await web.ExecuteScriptAsync("document.querySelector('[data-page=voice]').click()");
                await Task.Delay(350);
                await web.ExecuteScriptAsync("document.getElementById('setup-elapsed').scrollIntoView({block:'nearest',behavior:'instant'})");
                await Require(web,"(function(){const e=document.getElementById('setup-elapsed'),b=e.getBoundingClientRect();return !e.hidden && b.top>=0 && b.bottom<=innerHeight+1 && e.textContent.includes('4.32') && document.querySelector('main').scrollWidth<=document.querySelector('main').clientWidth+2;})()");
                using(var f=new FileStream(Path.Combine(Root,"timing.png"),FileMode.CreateNew,FileAccess.Write))
                    await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
                await web.ExecuteScriptAsync("document.querySelector('[data-page=overview]').click()");
                await Task.Delay(220);
            }
            if(i==0 || i==1 || i==5 || i==8){
                await Task.Delay(220);
                using(var f=new FileStream(Path.Combine(Root,Stage[i]+".png"),FileMode.CreateNew,FileAccess.Write))
                    await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,f);
            }
            if(i==0)await Task.Delay(350);
        }
        await WordSamples(web);
        await NearbySample(web);
        await ReviewSample(web);
        await SelectionSamples(web);
        await GuideSamples(web);
        latencies.Sort();
        Console.WriteLine("VOICE_VIEW_OK "+Stage.Length+" pulses="+pulses+" median="+
            latencies[latencies.Count/2]+" max="+latencies[latencies.Count-1]);
        result=0;
    }
    async void Start(object sender,EventArgs e){
        try{
            var env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(Root,"Profile"));
            await browser.EnsureCoreWebView2Async(env);
            var web=browser.CoreWebView2;
            web.SetVirtualHostNameToFolderMapping("orbit-view.invalid",Path.Combine(Root,"ui"),CoreWebView2HostResourceAccessKind.Deny);
            web.Settings.AreDevToolsEnabled=false;web.Settings.AreHostObjectsAllowed=false;
            web.Settings.IsGeneralAutofillEnabled=false;web.Settings.IsPasswordAutosaveEnabled=false;
            web.IsMuted=true;
            web.NavigationStarting+=(s,a)=>{if(a.Uri!=Home)a.Cancel=true;};
            web.NewWindowRequested+=(s,a)=>a.Handled=true;
            web.LaunchingExternalUriScheme+=(s,a)=>a.Cancel=true;
            web.DownloadStarting+=(s,a)=>a.Cancel=true;
            web.PermissionRequested+=(s,a)=>a.State=CoreWebView2PermissionState.Deny;
            web.AddWebResourceRequestedFilter("*",CoreWebView2WebResourceContext.All);
            web.WebResourceRequested+=(s,a)=>{
                if(!a.Request.Uri.StartsWith("https://orbit-view.invalid/",StringComparison.Ordinal))
                    a.Response=env.CreateWebResourceResponse(null,403,"Forbidden","");
            };
            web.WebMessageReceived+=Message;
            VoicePulse.Attach(this,Marker,()=>web.Source==Home,()=>{
                pulses++;
                web.PostWebMessageAsJson("{\"event\":\"voiceChanged\"}");
            });
            web.NavigationCompleted+=async(s,a)=>{
                try{if(a.IsSuccess)await Run(web);}catch(Exception ex){Console.WriteLine(ex.GetType().Name);result=4;}
                finally{Close();}
            };
            web.Navigate(Home);
        }catch(Exception ex){Console.WriteLine(ex.GetType().Name);result=3;Close();}
    }
    protected override bool ShowWithoutActivation { get { return true; } }
    TestVoiceView(bool small) {
        Opacity=0;ShowInTaskbar=false;StartPosition=FormStartPosition.Manual;
        Location=new Point(SystemInformation.VirtualScreen.Left-1830,SystemInformation.VirtualScreen.Top-1240);
        ClientSize=small?new Size(940,620):new Size(1212,780);
        timeout.Tick+=(s,e)=>{timeout.Stop();Close();};
        timeout.Start();Shown+=Start;Controls.Add(browser);browser.Dock=DockStyle.Fill;
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] static int Main(string[] args) {
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        var form=new TestVoiceView(args.Length==1 && args[0]=="small");
        Application.Run(form);return form.result;
    }
}
