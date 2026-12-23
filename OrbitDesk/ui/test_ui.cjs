// Offline contract tests. Only a tiny in-memory DOM and a fake host are used.
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const file = name=>fs.readFileSync(path.join(__dirname,name),'utf8');
const markup=file('index.html'), js=file('app.js');
const ids=Array.from(markup.matchAll(/\bid="([^"]+)"/g),m=>m[1]);
const settle=()=>new Promise(resolve=>setImmediate(resolve));
const band={device_id:"1234567812345678",name:"小米手环9 NFC",connected:false,paired:false};

test('a desktop-only host never suggests an Android pairing or equates a login with an authorization',async()=>{
  const {data,$,requests,poll,nav}=boot();await settle();
  data.desktopOnly=true;data.phoneKit=false;data.bandKit=true;
  await poll();await nav.devices.emit();
  for(const name of ['phone-bridge','phone-from-direct','phone-from-auth','guide-phone','guide-mobile-copy','mobile-auth-help']){
    assert.equal($(name).hidden,true,name);
  }
  for(const name of ['scan-phones','link-phone','phone-choice'])assert.equal($(name).disabled,true,name);
  for(const name of ['pc-check','pc-auth-help','guide-pc-copy'])assert.equal($(name).hidden,false,name);
  assert.match($('pc-next').textContent,/本机.*授权/);
  assert.match($('band-detail').textContent,/系统记录|有记录/);
  assert.match($('band-detail').textContent,/授权/);
  assert.match($('pc-grant').textContent,/未保存/);
  assert.match($('pc-pair').textContent,/未配对/);
  assert.match($('pc-receipt').textContent,/未联动/);
  assert.equal($('install').disabled,true);
  assert.ok(requests.every(x=>x.action==='status'));
  data.band.devices=[{...band,paired:true}];await poll();
  assert.equal($('pc-pair').textContent,'已配对');
  assert.equal($('pc-grant').textContent,'未保存');
  assert.match($('pc-next').textContent,/授权/);
  data.band.devices=[{...band,paired:true,saved:true}];await poll();
  assert.match($('pc-grant').textContent,/待验证/);
  assert.match($('pc-next').textContent,/验证并联动/);
  assert.ok($('install').disabled);
  $('observe-return').checked=true;await $('observe-return').emit('change');
  assert.doesNotMatch($('observe-note').textContent,/中转|互联/);
  assert.ok(requests.every(x=>x.action==='status'));
});

test('recovery is visible before any device has been paired and never sends pairing or reset commands',async()=>{
  const {data,$,poll,requests,nav}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[];await poll();await nav.devices.emit();
  const help=markup.match(/<details id="pc-recovery"[^>]*>([\s\S]*?)<\/details>/);
  assert.ok(help);
  assert.match(help[1],/下载 App 绑定手环/);
  assert.match(help[1],/同一.*小米账号/);
  assert.match(help[1],/清空.*停止|重置.*取消/);
  assert.doesNotMatch(help[1],/<button|<iframe|<a |<input|<form/);
  assert.doesNotMatch(markup,/选「连接新手机」再查找/);
  assert.ok(markup.indexOf('id="pc-recovery"')<markup.indexOf('id="step-pair"'));
  $('pc-recovery').open=true;await poll();
  assert.equal($('pc-recovery').open,true);
  assert.ok(requests.every(x=>x.action==='status'));
});

test('factory desk mode recovery stays readable offline and preserves the existing band binding',async()=>{
  const {data,$,poll,requests,nav}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[];await poll();await nav.devices.emit();
  const panel=markup.match(/<section[^>]*id="pc-check"[^>]*>([\s\S]*?)<\/section>/);
  const help=panel?.[1].match(/<details id="pc-desk-recovery">([\s\S]*?)<\/details>/);
  assert.ok(help,'include the factory desk mode FAQ in the computer connection card');
  assert.match(help[1],/<summary>[^<]*原厂桌搭模式[^<]*联动[^<]*<\/summary>/);
  assert.match(help[1],/设置 → 系统操作 → 重启.*普通表盘/s);
  assert.match(help[1],/重试联动.*立即联动.*手环.*✓.*星眸桌宠.*已联动/s);
  assert.match(help[1],/不要.*连接新手机.*解绑.*恢复出厂/);
  assert.doesNotMatch(help[1],/<button|<iframe|<a |<input|<form/);
  const faq=$('pc-desk-recovery');
  assert.equal($('pc-check').hidden,false);
  assert.ok(!faq.hidden);
  faq.open=true;data.band.devices=[{...band,saved:true}];await poll();
  assert.equal(faq.open,true);
  assert.ok(requests.every(x=>x.action==='status'));
});

test('direct status tracks current selection and requires a fresh pet receipt',async()=>{
  const {data,$,poll,requests}=boot();await settle();data.desktopOnly=true;
  data.band.devices=[];await poll();
  assert.match($('pc-next').textContent,/查找/);
  assert.equal($('quick-band').disabled,true);
  data.band.devices=[{...band,connected:true}];await poll();
  assert.ok($('quick-band').disabled);
  assert.match($('pc-next').textContent,/占用|已有连接|已连接/);
  data.band.devices=[{...band,device_id:'bbbbbbbbbbbbbbbb',saved:true}];await poll();
  assert.match($('pc-next').textContent,/选择/);
  assert.ok($('quick-band').disabled);
  assert.doesNotMatch($('pc-grant').textContent,/保存|验证/);
  data.band.devices=[band];data.band.error='RADIO_UNAVAILABLE';await poll();
  assert.match($('pc-next').textContent,/蓝牙/);
  assert.ok($('quick-band').disabled);
  delete data.band.error;
  const active=data.band.link={running:true,route:'direct',state:'LINKED',ack:0};
  await poll();assert.equal($('pc-receipt').textContent,'等待回执');
  Object.assign(active,{ack:1,state:'ACK',fresh:false});await poll();
  assert.notEqual($('pc-receipt').textContent,'已回应');
  active.fresh=true;await poll();
  assert.equal($('pc-receipt').textContent,'已回应');
  assert.ok($('quick-band').disabled);
  active.last_event='hide';await poll();
  assert.notEqual($('pc-receipt').textContent,'已回应');
  assert.ok(requests.every(x=>x.action==='status'));
});

test('a saved band with only a Windows connection offers a direct retry but cannot write software',async()=>{
  const {data,$,requests,poll,replies}=boot();await settle();
  data.desktopOnly=true;
  data.band.devices=[{...band,saved:true,connected:true,pending:false}];
  data.band.link={route:'direct',running:false,state:'ERROR',error:'BAND_DIAL_TIMEOUT',
     previous_end:{at:1700000000,reason:'RECEIPT_LOST',ack:207,frames:992}};
  data.band.resume={eligible:true,enabled:true,paused:false};
  await poll();
  assert.equal($('quick-band').disabled,false);
  assert.equal($('link-band').disabled,false);
  assert.equal($('home-resume').hidden,false);
  assert.equal($('home-resume').disabled,false);
  assert.match($('band-badge').textContent,/中断|未联动/);
  assert.match($('band-detail').textContent,/联动/);
  assert.match($('pc-next').textContent,/联动/);
  assert.doesNotMatch($('pc-next').textContent,/占用/);
  assert.match($('previous-end').textContent,/回执中断|回执停止/);
  assert.ok($('quick-upgrade').hidden);
  for (const btn of ['upgrade','open-band','install','pair-local'])assert.ok($(btn).disabled);
  assert.equal($('auto-band').checked,true);
  replies.linkBand=()=>({authenticated:true,installed:true,link:{route:'direct',state:'LINKED',running:true}});
  await $('home-resume').emit();
  const a=requests.filter(x=>x.action!=='status');
  assert.deepEqual(a.map(x=>[x.action,x.args]),[['linkBand',{device_id:band.device_id}]]);
  data.band.link={running:true,state:'ACK',route:'direct',ack:1,fresh:true};await poll();
  assert.equal($('home-resume').hidden,true);
  assert.equal($('band-badge').textContent,'已联动');
  assert.equal($('previous-end').hidden,true);
});
test('auto switch never selects an unknown, provisional or ambiguous device or sends a grant',async()=>{
  const {data,$,poll,requests,replies}=boot();await settle();data.desktopOnly=true;
  const saved={...band,saved:true,connected:true};
  data.band.resume={eligible:true,enabled:true};
  for(const items of [[band],[{...saved,pending:true}],[saved,{...saved,device_id:'1010101010101010'}]]){
    data.band.devices=items;await poll();
    assert.ok($('auto-band-row').hidden);
    assert.ok($('home-resume').hidden);
  }
  assert.ok(requests.every(x=>x.action==='status'));
  data.band.devices=[saved];await poll();
  replies.bandAuto=()=>({ok:true});
  $('auto-band').checked=false;await $('auto-band').emit('change');
  assert.deepEqual(requests.filter(x=>x.action!=='status').map(x=>[x.action,x.args]),
      [['bandAuto',{device_id:band.device_id,enabled:false}]]);
});
test('direct one-step action issues one request, never installs and never supplies a grant from the web page',async()=>{
  const {data,$,poll,replies,requests}=boot();await settle();data.desktopOnly=true;
  data.band.devices=[{...band,saved:true}];await poll();
  const post=()=>requests.filter(x=>x.action!=='status');
  $('observe-return').checked=true;
  for(const [response,message] of [
    [{ok:false,error:'NOT_INSTALLED'},/未安装|尚未安装/],
    [{ok:false,error:'AUTH_FAILED'},/授权验证失败/],
    [{link:{running:true}},/未确认|尚未确认/],
    [{authenticated:true,installed:true,save_error:true},/无法保存/],
    [{authenticated:true,installed:true},/等待.*回执/]
  ]){
    requests.length=0;replies.linkBand=()=>response;
    await $('quick-band').emit();
    assert.deepEqual(post().map(x=>[x.action,x.args]),[['linkBand',{device_id:band.device_id,observe_only:true}]]);
    assert.match($('notice').textContent,message);
    assert.ok($('install').disabled);
  }
});

test('an empty list explains the separate connection before and after a real search',async()=>{
  let t=30000;
  const {$,data,requests,poll,nav}=boot(null,()=>t);
  data.band.devices=[];await settle();await poll();
  for(const id of ['pair-state','band-badge','guide-band-state'])assert.equal($(id).textContent,'待查找');
  assert.match($('band-detail').textContent,/手环.*单独.*查找/);
  assert.doesNotMatch($('band-detail').textContent,/开启蓝牙|关闭|不可用/);
  assert.equal($('dock-badge').textContent,'可用');
  assert.match(markup,/id="band-jump"[^>]+data-section="direct-settings"/);
  assert.ok(!requests.some(x=>x.action==='scan'));
  await nav.devices.emit();
  await $('scan').emit();
  for(const id of ['pair-state','band-badge','guide-band-state'])assert.equal($(id).textContent,'本轮未找到');
  assert.match($('band-detail').textContent,/经典蓝牙.*广播/);
  assert.equal($('channel').hidden,false);
  assert.match($('channel').textContent,/广播.*无需解绑/);
  assert.equal($('check-band').disabled,true);
  await nav.overview.emit();t+=89999;await poll();
  assert.equal($('band-badge').textContent,'本轮未找到');
  t++;await poll();
  assert.equal($('band-badge').textContent,'待查找');
  assert.ok(requests.every(x=>['status','scan'].includes(x.action)));
});

test('a failed read, lost candidate, phone link, or clock jump invalidate an empty scan',async()=>{
  let t=1000000;
  const {$,data,requests,poll,nav}=boot(null,()=>t);await settle();
  await nav.devices.emit();data.band.devices=[];await poll();
  for(const reason of ['fault','candidate','phone','clock']){
    await $('scan').emit();
    assert.equal($('band-badge').textContent,'本轮未找到');
    if(reason==='fault'){
      data.band.error='RADIO_UNAVAILABLE';await poll();
      assert.equal($('band-badge').textContent,'读取失败');
      assert.match($('band-detail').textContent,/蓝牙/);
      delete data.band.error;
    }
    if(reason==='candidate'){
      data.band.devices=[band];await poll();
      assert.equal($('band-badge').textContent,'系统记录');
      data.band.devices=[];
    }
    if(reason==='phone'){
      data.band.link={running:true,route:'phone',state:'ACK',ack:1};await poll();
      assert.match($('band-detail').textContent,/手机/);
      delete data.band.link;
    }
    if(reason==='clock'){t--;await poll();t++;}
    await poll();
    assert.doesNotMatch($('band-badge').textContent,/本轮|已连接/);
  }
  assert.ok(requests.every(x=>['status','scan'].includes(x.action)));
});

test('overview distinguishes a saved Dot whose standby is off from a failed call',async()=>{
  const {data,$,poll,requests}=boot();await settle();
  data.voice.bound=true;data.voice.running=false;data.voice.state='OFF';
  await poll();
  assert.equal($('voice-badge').textContent,'待机未开启');
  assert.match($('voice-detail').textContent,/已保存.*开启.*唤醒/);
  assert.doesNotMatch($('voice-detail').textContent,/已停止|故障|连接失败/);
  data.settings.quietStandby=true;await poll();
  assert.match($('voice-detail').textContent,/已保存.*按键/);
  assert.equal(requests.some(m=>m.action==='start'),false);
});

test('home attributes dock levels to Windows reads only and forgets lost, malformed and outdated status',async()=>{
  let now=Date.UTC(2026,11,21,9,23,17);
  const {$,data,poll,replies,requests,nav}=boot(undefined,()=>now);await settle();
  Object.assign(data.dock,{mic:'ready',speaker:'ready',usb:{state:'removed',age:300},battery:100});
  await poll();
  const cell=$('home-dock-battery'), source=$('home-dock-source');
  assert.equal(cell.textContent,'100%');
  assert.match(source.textContent,/Windows.*\d{2}:23:17.*延迟/);
  assert.doesNotMatch(source.textContent,/充电|供电|电压|实测/);
  const original=source.textContent;now+=11000;await nav.diag.emit();await nav.overview.emit();
  assert.equal(source.textContent,original);
  data.dock.battery=0;await poll();
  assert.equal(cell.textContent,'0%');assert.equal(cell.dataset.level,'low');
  for(const bad of [NaN, -1, 101, '100',null,true,4.2,{},['100']]){
    data.dock.battery=bad;await poll();assert.equal(cell.textContent,'电量未报告');
    assert.equal(source.textContent,'');assert.equal(cell.dataset.level,'none');
  }
  for(const bad of [{online:false},{speaker:'multiple'},{mic:'missing'},{suffix:'abc'}]){
    Object.assign(data.dock,{suffix:'8352',mic:'ready',speaker:'ready',online:true,battery:80},bad);
    await poll();assert.doesNotMatch(cell.textContent,/%/);assert.equal(source.textContent,'');
  }
  Object.assign(data.dock,{suffix:'8352',battery:44});await poll();assert.equal(cell.textContent,'44%');
  replies.status=()=>({ok:false,error:'STATUS_FAILED'});await poll();
  assert.doesNotMatch(cell.textContent,/%/);assert.equal(source.textContent,'');
  assert.equal(requests.some(m=>/scan|start|linkBand|installBand|openBand/i.test(m.action)),false);
});

test('home limits band charge to a recent healthy direct session and never borrows the speaker value',async()=>{
  const {data,$,poll}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,connected:true}];
  Object.assign(data.dock,{mic:'ready',speaker:'ready',battery:89});
  await poll();
  const cell=$('home-band-battery'),source=$('home-band-source');
  assert.equal(cell.textContent,'电量待直连');
  const good={route:'direct',running:true,state:'ACK',ack:3,fresh:true,power_age:8,
    power:{percent:0,charge:'charging'}};
  for(const [charge,word] of [['charging','充电中'],['unknown','供电未知'],['unplugged','未充电'],['full','已充满']]){
    data.band.link={...good,power:{percent:charge==='full'?100:0,charge}};
    await poll();
    assert.equal(cell.textContent,(charge==='full'?100:0)+'% · '+word);
    assert.match(source.textContent,/联动手环.*8 秒前/);
    assert.equal($('home-dock-battery').textContent,'89%');
  }
  data.band.link={...good,power_age:210};await poll();assert.match(cell.textContent,/0%/);
  for(const change of [{running:false},{route:'phone'},{route:undefined},{state:'ERROR'},{last_event:'hide'},
    {fresh:false},{ack:0},{power_age:211},{power_age:-1},{power_age:null},{power_age:'9'},{power_age:undefined},
    {power:{charge:['charging'],percent:42}},{power:{charge:'private',percent:42}},
    {power:{charge:'full',percent:101}},{power:{charge:'charging',percent:true}},{power:undefined}]){
    data.band.link={...good,...change};await poll();
    assert.doesNotMatch(cell.textContent,/%|充电中|已充满|private/);assert.equal(source.textContent,'');
    assert.equal($('home-dock-battery').textContent,'89%');
  }
  assert.equal(cell.textContent,'电量待回报');
});

test('the reported dock battery requires fresh ports and never makes a USB or power claim',async()=>{
  const {$,data,poll,requests}=boot();await settle();
  Object.assign(data.dock,{mic:'ready',speaker:'ready',usb:{state:'removed',age:300}});
  for(const n of [0,5,68,100]){
    data.dock.battery=n;await poll();
    assert.equal($('dock-battery').textContent,n+'%');
    assert.equal($('check-dock-battery').textContent,n+'%');
    assert.doesNotMatch($('dock-detail').textContent,/充电|关机|电源/);
    assert.equal($('dock-usb').textContent,'未检测到');
    assert.equal($('dock-badge').textContent,'可用');
    assert.doesNotMatch($('check-power').textContent,/%/);
  }
  for(const n of [null,-1,101,1.5,true,'100','private',undefined]){
    data.dock.battery=n;await poll();
    assert.equal($('dock-battery').textContent,'未报告');
    assert.doesNotMatch($('check-dock-battery').textContent,/%|private/);
  }
  data.dock.battery=78;
  for(const field of ['online','mic','speaker','suffix']){
    const old=data.dock[field];data.dock[field]=field==='online'?false:'missing';await poll();
    assert.doesNotMatch($('dock-battery').textContent,/%/);
    assert.doesNotMatch($('check-dock-battery').textContent,/%/);
    data.dock[field]=old;
  }
  assert.ok(requests.every(x=>x.action==='status'));
});

test('the device page explains saved recovery policy without enabling it or promising power',async()=>{
  const {$,data,poll,requests}=boot();await settle();
  data.settings.reconnect=false;await poll();
  assert.match($('dock-recovery').textContent,/未开启.*按键与唤醒/);
  data.settings.reconnect=true;await poll();
  assert.match($('dock-recovery').textContent,/已开启.*一次/);
  assert.match($('dock-recovery').textContent,/无法.*开机/);
  assert.ok(requests.every(x=>x.action==='status'));
});

test('USB timing is approximate and is never interpreted as evidence of physical power',async()=>{
  const {$,replies,nav,requests}=boot();await settle();await nav.devices.emit();
  for(const [delta,visible] of [[129,/约 129 秒后.*同类 USB/],[-122,/约 122 秒前.*同类 USB/],
    [1,/约在同一时间.*同类 USB/],[0,/约在同一时间.*同类 USB/],[false,null],[-601,null],[null,null],[129.5,null],[601,null],['private',null]]){
    replies.dockHistory=()=>({result:'found',count:1,limited:false,episodes:[
      {first:'speaker',age_s:800,before_s:831,spread_ms:280,back_ms:304000,usb_offset_s:delta}]});
    await $('dock-history').emit();
    const why=$('dock-history-rows').children[0].children[1].textContent;
    if(visible)assert.match(why,visible);
    else assert.doesNotMatch(why,/USB/);
    assert.doesNotMatch(why,/关机|掉电|断电|private/);
  }
  assert.ok(requests.every(x=>['status','dockHistory'].includes(x.action)));
});

test('nearby band names are opt-in hints, never connection or authorization',async()=>{
  let t=20000;
  const {$,replies,requests,nav,data,poll}=boot(null,()=>t);
  await settle();data.band.devices=[];await nav.devices.emit();await poll();
  assert.equal(requests.filter(x=>x.action==='nearby').length,0);
  for(const [result,ok] of [['nfc',/NFC.*不能确认/],['nfcpid',/产品编号.*9 NFC.*不能确认/],['band9pid',/产品编号.*9 系列.*无法确认 NFC/],['band9',/手环 9.*无法确认 NFC/],['none',/没收到.*不能判断/],['unavailable',/未完成/],['radio',/蓝牙不可用/],['quiet',/没有收到.*广播.*无法判断/]]){
    replies.nearby=()=>({result,privateName:'speaker-SECRET'});
    await $('nearby-band').emit();
    assert.equal($('nearby-band-result').hidden,false);
    assert.match($('nearby-band-result').textContent,ok);
    assert.doesNotMatch($('nearby-band-result').textContent,/SECRET/);
    for(const id of ['check-band','install','open-band','link-band'])assert.equal($(id).disabled,true);
    await poll();
  }
  assert.ok(requests.every(x=>['status','nearby'].includes(x.action)));
  assert.deepEqual(requests.filter(x=>x.action==='nearby').map(x=>x.args),Array(8).fill({target:'band'}));
  t+=60000;await poll();
  assert.equal($('nearby-band-result').hidden,true);
  assert.equal($('nearby-band-result').textContent,'');
});
test('nearby dock is tied to the current configured suffix and never changes routing',async()=>{
  const {$,replies,requests,nav,data,poll}=boot();
  await settle();await nav.devices.emit();
  data.dock={online:false,safe:false,suffix:null};await poll();
  assert.equal($('nearby-dock').disabled,true);
  data.dock.suffix='A11A';await poll();
  replies.nearby=()=>({result:'dock',extra:'AB23'});
  await $('nearby-dock').emit();
  assert.deepEqual(requests.filter(x=>x.action==='nearby').map(x=>x.args),[{target:'dock',suffix:'A11A'}]);
  const out=$('nearby-dock-result');
  assert.match(out.textContent,/尾号 A11A.*广播.*音频/);
  assert.doesNotMatch(out.textContent,/AB23/);
  assert.equal($('start').disabled,true);
  data.dock.suffix='A11B';await poll();
  assert.equal(out.hidden,true);
  replies.nearby=()=>({result:'nfc'});
  await $('nearby-dock').emit();
  assert.match(out.textContent,/未完成/);
  assert.ok(requests.every(x=>['status','nearby'].includes(x.action)));
});
test('a running scan is cancelable on navigation and cannot block a call or leak a stale result',async()=>{
  const {$,requests,replies,nav,hostMessage,data,poll}=boot();
  await settle();await nav.devices.emit();
  replies.nearby=()=>({defer:true});
  for(const reason of ['manual','nav','call','link','suffix','scan']){
    data.voice={running:true,bound:true,fresh:true,state:'DOCK_OFFLINE'};
    data.band.link={running:false};await nav.devices.emit();await poll();
    const target=reason==='suffix'?'dock':'band',other=target==='band'?'dock':'band';
    await $('nearby-'+target).emit();
    const id=requests.at(-1).id;
    assert.equal(requests.at(-1).action,'nearby');
    assert.match($('nearby-'+target+'-result').textContent,/检查中/);
    assert.equal($('nearby-'+other).disabled,true);
    const count=()=>requests.filter(x=>x.action==='cancelNearby').length;
    const prior=count();
    if(reason==='manual')await $('nearby-band').emit();
    if(reason==='nav')await nav.voice.emit();
    if(reason==='scan')await $('scan').emit();
    if(reason==='call'){
      data.voice.state='SPEAKING';await poll();
      assert.equal($('hangup').disabled,false);
      assert.equal($('nearby-band').disabled,true);
    }
    if(reason==='link'){
      data.band.link.running=true;await poll();
      assert.equal($('nearby-band').disabled,true);
    }
    if(reason==='suffix'){data.dock.suffix='0999';await poll();}
    assert.equal(count(),prior+1);
    hostMessage({id,ok:true,result:target==='band'?'nfc':'dock'});await settle();
    assert.equal($('nearby-'+target+'-result').hidden,true);
  }
});
test('nearby actions are native-only, bounded and exclude addresses and payloads',()=>{
  const host=file('../Desk.cs'),probe=file('../NearbyProbe.cs');
  assert.match(host,/action=="nearby"/);
  assert.match(host,/NearbyProbe\.CanScan/);
  assert.match(host,/!ActivePairWindow\(\)[^;]*busy/);
  assert.match(probe,/BluetoothLEScanningMode\.Active/);
  assert.match(probe,/watcher\.Stop\(\)/);
  assert.match(probe,/GetSectionsByType\(0x16\)/);
  assert.match(probe,/service!=0xfe95/i);
  assert.doesNotMatch(probe,/ReadBytes|ReadBuffer|ReadString|ReadUInt64|ReadInt64|BluetoothLEDevice|GetRawSignalStrength|DataReader\.LoadAsync/);
  assert.doesNotMatch(probe,/BluetoothAddress|DataSections|ManufacturerData|\.PairAsync|CreateFromId|FromBluetoothAddress|Console\.|System\.IO/);
});

test('native confirmation explains the selected policy and rejects other commands or untyped inputs',()=>{
  const host=file('../Desk.cs');
  assert.match(host,/action!="linkPhone" && action!="linkBand"/);
  assert.match(host,/!true\.Equals\(args\["observe_only"\]\)/);
  assert.match(host,/DeviceConsent\(action,device,saved,observeOnly,/);
  assert.match(host,/if\(link\)hint\.Text=observeOnly\?"[^"]*90 秒/);
  assert.match(host,/observeOnly\?"[^"]*90 秒[^"]*":"[^"]*15 秒/g);
  assert.match(host,/if\(action=="linkPhone"\)[\s\S]{1,400}if\(!ConfirmDecision\(action,"",observeOnly\)\)return Error\("CANCELLED"\)/);
  assert.match(host,/form\.CancelButton=cancel;form\.ActiveControl=cancel;/);
  assert.match(host,/using\(var notice=Decision\(action,value,observeOnly\)\)return notice\.ShowDialog\(this\)==DialogResult\.OK/);
});

test('temporary return mode is an explicit session choice, never a persistent preference or extra permission',async()=>{
  for(const mobile of [false,true]){
    const {$,data,nav,requests,replies,poll}=boot();
    await settle();
    await nav.devices.emit();await poll();
    assert.ok(ids.includes('observe-return'));
    assert.equal(Boolean($('observe-return').checked),false);
    assert.equal($('observe-return').disabled,false);
    $('observe-return').checked=true;
    await $('observe-return').emit('change');
    await poll();
    assert.ok($('observe-return').checked);
    assert.match($('observe-note').textContent,/90 秒/);
    const phone_id='11223344eeffda22';
    const route=mobile?'phone':'direct', action=mobile?'linkPhone':'linkBand';
    const link={running:true,state:'ACK',route,observe_only:true,ack:7,frames:112,light:'held',
        returns:0,reopen_attempts:0,recoveries:0,fresh:true,advancing:true};
    replies[action]=()=>{data.band.link=link;return mobile?{phone_link:true}:{link};};
    if(mobile){
      replies.listPhones=()=>({phones:[{phone_id,name:'phone'}]});
      await $('scan-phones').emit();$('phone-choice').value=phone_id;await $('phone-choice').emit('change');
      await $('link-phone').emit();
    }else{
      replies.checkBand=()=>({authenticated:true,installed:true,installed_version:11});
      await $('check-band').emit();await $('link-band').emit();
    }
    assert.deepEqual(requests.find(x=>x.action===action).args,{...(mobile?{phone_id}:{device_id:band.device_id}),observe_only:true});
    assert.equal($('observe-return').disabled,true);
    Object.assign(link,{state:'RECOVERING',last_event:'light'});await poll();
    assert.match($('hero-title').textContent,/等待.*返回/);
    assert.match($('link-guide').textContent,/90 秒/);
    assert.doesNotMatch($('link-guide').textContent,/正在尝试重新打开/);
    assert.equal($('link-light').textContent,'未确认');
    assert.ok($('send-states').children.every(x=>x.disabled));
    Object.assign(link,{state:'ACK',returns:1,last_event:'beat'});await poll();
    assert.match($('check-recovery').textContent,/自行返回 1 次/);
    Object.assign(link,{state:'OFF',running:false,end:'not_returned'});await poll();
    assert.match($('check-frames').textContent,/90 秒/);
    assert.match($('link-guide').textContent,/已结束/);
    assert.ok(!requests.some(r=>['settings','openBand','start','installBand'].includes(r.action)));
  }
});

test('new speaker requires a fresh exact choice, normal Windows pairing and a separate audio selection',async()=>{
  const {nav,$,requests,data,replies,poll}=boot();await settle();
  await nav.devices.emit();requests.length=0;
  data.dock={suffix:null,safe:false,online:false};await poll();
  const token='2'.repeat(32);
  replies.listNewSpeakers=()=>({choices:[
    {suffix:'9A2B',state:'available',ticket:token},
    {suffix:'9124',state:'duplicate'},
    {suffix:'0001',state:'incomplete'},
    {suffix:'8152',state:'paired'},
    {suffix:'<bad>',state:'available',ticket:'3'.repeat(32)}]});
  assert.ok(!requests.some(r=>r.action==='listNewSpeakers'));
  await $('find-new-dock').emit();
  assert.equal($('new-dock-choice').value,'');
  assert.equal($('pair-new-dock').disabled,true);
  assert.equal($('new-dock-choice').children.length,5);
  $('new-dock-choice').value=token;await $('new-dock-choice').emit('change');
  assert.equal($('pair-new-dock').disabled,false);
  replies.pairNewSpeaker=()=>({paired:true,defaults:'changed',suffix:'9A2B'});
  await $('pair-new-dock').emit();await settle();
  assert.deepEqual(requests.filter(x=>x.action!=='status').map(x=>[x.action,x.args]),[
    ['listNewSpeakers',{}],['pairNewSpeaker',{ticket:token}]]);
  assert.match($('new-dock-note').textContent,/默认/);
  assert.match($('new-dock-note').textContent,/已配对/);
  assert.equal($('pair-new-dock').disabled,true);
  assert.ok(!data.dock.suffix);
  assert.match(file('../Desk.cs'),/speakerFlow\.Pair[\s\S]{0,160}ConfirmDecision\("pairNewSpeaker",suffix\)/);
  assert.ok(!file('../WindowsSpeaker.cs').includes('UnpairAsync'));
});
test('speaker discovery rejects duplicate offers, stale pairing and media contention',async()=>{
  const {nav,$,requests,data,replies,poll}=boot();await settle();await nav.devices.emit();
  const ticket='1'.repeat(32);
  const choose=async()=>{$('new-dock-choice').value=ticket;await $('new-dock-choice').emit('change');};
  replies.listNewSpeakers=()=>({choices:[{suffix:'1000',state:'available',ticket},{suffix:'1000',state:'available',ticket}]});
  await $('find-new-dock').emit();
  assert.equal($('new-dock-choice').disabled,true);
  assert.equal($('pair-new-dock').disabled,true);
  replies.listNewSpeakers=()=>({choices:[{suffix:'1234',state:'available',ticket}]});
  await $('find-new-dock').emit();await choose();
  assert.equal($('pair-new-dock').disabled,false);
  data.voice.running=true;await poll();
  assert.equal($('pair-new-dock').disabled,true);
  assert.equal($('find-new-dock').disabled,true);
  data.voice.running=false;await poll();
  assert.equal($('pair-new-dock').disabled,true);
  await $('find-new-dock').emit();await choose();
  replies.pairNewSpeaker=()=>({ok:false,error:'DOCK_PAIR_UNCERTAIN'});
  await $('pair-new-dock').emit();
  assert.match($('new-dock-note').textContent,/未能确认/);
  assert.equal($('pair-new-dock').disabled,true);
  assert.equal(requests.filter(m=>m.action==='pairNewSpeaker').length,1);
});
test('the Windows USB indicator stays independent of the selected Bluetooth endpoints and band power',async()=>{
  const {$,nav,requests,data,poll}=boot();await settle();await nav.devices.emit();
  Object.assign(data.dock,{online:false,safe:false,mic:'missing',speaker:'ready',usb:{state:'present',age:82}});
  await poll();
  assert.ok(requests.some(m=>m.action==='status' && m.args.detail===true));
  assert.equal($('dock-mic').textContent,'未检测到');
  assert.equal($('dock-speaker').textContent,'已识别');
  assert.match($('dock-usb').textContent,/已识别/);
  assert.match($('check-usb').textContent,/1 分钟前接入/);
  assert.match($('route-detail').textContent,/只识别到扬声器/);
  assert.equal($('check-safe').textContent,'待确认');
  assert.equal($('start').disabled,true);
  assert.doesNotMatch($('check-power').textContent,/充电/);
  Object.assign(data.dock,{online:true,safe:true,mic:'ready',usb:{state:'removed',age:19983}});
  await poll();
  assert.match($('dock-usb').textContent,/未检测到/);
  assert.match($('check-usb').textContent,/5 小时前移除/);
  assert.match($('route-detail').textContent,/已就绪/);
  assert.match($('check-audio').textContent,/可用/);
  assert.equal($('reconnect').disabled,true);
  assert.ok(!requests.some(m=>m.action==='reconnect'||m.action==='selectDock'));
});
test('USB age and ambiguous microphones stay advisory and sanitized',async()=>{
  const {$,nav,data,poll}=boot();await settle();await nav.diag.emit();
  Object.assign(data.dock,{online:false,safe:false,mic:'multiple',speaker:'missing',usb:{state:'multiple',age:50}});
  await poll();
  assert.match($('check-usb').textContent,/多个/);
  assert.doesNotMatch($('check-usb').textContent,/秒|分钟/);
  assert.match($('check-mic').textContent,/多个/);
  assert.match($('route-detail').textContent,/多个/);
  data.dock.usb={state:'present',age:-30};data.dock.mic='ready';await poll();
  assert.match($('route-detail').textContent,/只识别到麦克风/);
  assert.doesNotMatch($('check-usb').textContent,/前/);
  for(const bad of [{state:'__proto__'},{state:'raw identifier'},'raw identifier',null]){
    data.dock.usb=bad;data.dock.mic='raw identifier';await poll();
    assert.match($('check-usb').textContent,/待确认/);
    assert.equal($('check-mic').textContent,'待确认');
    assert.doesNotMatch($('dock-mic').textContent,/raw/);
  }
  data.dock={usb:{state:'unseen'}};await poll();
  assert.match($('dock-mic').textContent,/待选择/);
  assert.match($('check-usb').textContent,/没有记录/);
});
test('handheld developer package export is explicit and never takes an input path',async()=>{
  const {data,$,nav,poll,replies,requests}=boot();await settle();await nav.devices.emit();
  assert.equal($('save-band-kit').disabled,true);
  assert.equal($('save-band-kit').hidden,true);
  assert.ok(!requests.some(x=>x.action==='saveBandKit'));
  data.bandKit=true;await poll();
  assert.equal($('save-band-kit').disabled,false);
  assert.equal($('save-band-kit').hidden,false);
  assert.match($('band-kit-note').textContent,/小米的应用安装权限/);
  replies.saveBandKit=()=>({saved:true});
  requests.length=0;
  await $('save-band-kit').emit();
  assert.deepEqual(requests.filter(x=>x.action!=='status').map(x=>[x.action,x.args]),[['saveBandKit',{}]]);
  assert.match($('band-kit-note').textContent,/已保存.*V1.*未安装/);
  await poll();assert.match($('band-kit-note').textContent,/已保存/);
  assert.match(markup,/小米的应用安装权限/);
  assert.match(file('../Desk.cs'),/action=="saveBandKit"[\s\S]{0,500}SaveFileDialog/);
});
test('the optional Android test package is a local save, not a radio or installer request',async()=>{
  const {data,$,nav,poll,replies,requests}=boot();await settle();await nav.devices.emit();
  assert.equal($('save-phone-kit').disabled,true);
  assert.ok(!requests.some(x=>x.action==='savePhoneKit'));
  data.phoneKit=true;await poll();
  assert.equal($('save-phone-kit').disabled,false);
  assert.match($('phone-kit-note').textContent,/公开签名/);
  replies.savePhoneKit=()=>({saved:true});
  requests.length=0;
  await $('save-phone-kit').emit();
  assert.deepEqual(requests.filter(x=>x.action!=='status').map(x=>[x.action,x.args]),[['savePhoneKit',{}]]);
  assert.match($('phone-kit-note').textContent,/已保存/);
  await poll();assert.match($('phone-kit-note').textContent,/已保存/);
  assert.match(markup,/小米的应用安装权限/);
  assert.match(file('../Desk.cs'),/action=="savePhoneKit"[\s\S]{0,500}SaveFileDialog/);
});
test('Xiaomi account route stays on the paired Android phone and does not start direct pairing',async()=>{
  const {requests,$,data,poll}=boot();await settle();
  data.band.devices=[];await poll();
  assert.ok(ids.includes('phone-from-direct'));
  const bridge=markup.slice(markup.indexOf('id="phone-bridge"'),markup.indexOf('id="direct-settings"'));
  assert.match(bridge,/打开小米运动健康/);
  assert.match(bridge,/小米账号/);
  assert.match(bridge,/已连接/);
  assert.match(bridge,/无须输入设备授权码/);
  assert.doesNotMatch(bridge,/<iframe|<input|type="password"|https?:\/\//);
  let jumps=0;
  $('phone-bridge').scrollIntoView=()=>{jumps++;};
  for(const trigger of ['phone-from-direct','phone-from-auth']){
    $('phone-bridge').open=false;requests.length=0;
    await $(trigger).emit();
    assert.equal($('phone-bridge').open,true);
    assert.deepEqual(requests.filter(x=>x.action!=='status'),[]);
  }
  assert.equal(jumps,2);
});
test('setup guide is read only, advises the owner before changing links and can jump directly to Android',async()=>{
  const {requests,data,$,poll}=boot();await settle();
  assert.ok(ids.includes('open-guide') && ids.includes('setup-guide'));
  data.voice.bound=true;await poll();
  requests.length=0;
  await $('open-guide').emit();
  assert.equal($('setup-guide').open,true);
  assert.match($('guide-dot-state').textContent,/已绑定/);
  assert.match($('guide-dock-state').textContent,/可用/);
  assert.match($('guide-codex-state').textContent,/未开启/);
  data.band.devices[0]={...band,connected:true};
  data.dock={suffix:'8352',online:false,safe:false};data.voice.bound=false;await poll();
  assert.match($('guide-band-state').textContent,/系统已连接/);
  assert.match($('guide-dock-state').textContent,/未就绪|离线/);
  assert.match($('guide-dot-state').textContent,/未绑定|待绑定/);
  assert.ok(markup.indexOf('已有设备授权码')<markup.indexOf('连接新手机'));
  let jump=false;
  $('phone-bridge').scrollIntoView=()=>{jump=true;};
  await $('guide-phone').emit();
  assert.ok(jump && $('phone-bridge').open);
  assert.equal($('setup-guide').open,false);
  assert.equal($('devices').hidden,false);
  assert.ok(!requests.filter(r=>r.action!=='status').length);
});
test('V1 ships neutral prompts and no preview build numbers or developer notes on the standard screens',async()=>{
  const guide=file('../faces/PROMPT.md');
  const {requests,$,data,nav,poll}=boot();await settle();
  const visible=[markup,guide].join('\n');
  assert.doesNotMatch(visible,/\bv1[0-7]\b|\bv[89]\b|未附带字库|测试版|测试包|开发对接|实验版|临时占位|安装调试|仅供调试|Microsoft Fluent System Icons/);
  assert.doesNotMatch(guide,/桌宠[ ]*V\d|星眸桌搭[ ]*\d+\.\d|Mimi|咪咪|8352|v16|v17/);
  assert.match(markup,/关于与许可/);
  assert.match(markup,/MiSans/);
  data.appVersion='1.0.0';data.band.link={state:'ACK',running:true,route:'direct',fresh:true,version:17,ack:3,reported_face:'idle'};
  await nav.devices.emit();await poll();
  assert.match($('band-pet-version').textContent,/运行中 V1$/);
  assert.match($('band-build').textContent,/1\.0\.0/);
  assert.doesNotMatch($('version-note').textContent,/v1[67]/);
  assert.equal(requests.some(q=>q.action==='updateBand'),false);
});
test('Doc shortcuts are fixed, keyboard friendly, local by default and leave the current page untouched',async()=>{
  const {requests,$,nav,replies}=boot();await settle();await nav.faces.emit();requests.length=0;
  const native=file('../Desk.cs');
  const bottom=markup.slice(markup.indexOf('class="sidebar-end"'),markup.indexOf('</aside>'));
  for(const [id,method,label,url] of [
    ['doc-bili','docTeaching','Doc的AI教学','https://space.bilibili.com/12710942/'],
    ['doc-home','docHomepage','Doc的个人主页','https://docworkbox.com/']]){
    assert.ok(bottom.includes('id="'+id+'"') && bottom.includes(label));
    assert.ok(native.includes('"'+url+'"'));
    assert.equal(requests.some(q=>q.action===method),false);
    replies[method]=()=>({opened:true});
    $(id).events.click({isTrusted:false});await settle();
    assert.equal(requests.some(q=>q.action===method),false);
    $(id).events.click({isTrusted:true});await settle();
    assert.deepEqual(requests.filter(q=>q.action===method).map(q=>q.args),[{}]);
    assert.equal($('faces').hidden,false);
  }
  assert.equal(requests.some(q=>['settings','choose','testFaces','start','linkBand','stop','sendFace','unlinkBand'].includes(q.action)),false);
  assert.match(native,/action=="docTeaching"[\s\S]{0,250}ActivePairWindow\(\)/);
  assert.match(native,/web\.NewWindowRequested\+=\(s,a\)=>\{a\.Handled=true;/);
  assert.match(native,/web\.NavigationStarting\+=\(s,a\)=>\{if\(a\.Uri!=Home\)a\.Cancel=true;/);
  assert.doesNotMatch(js,/https:\/\/(?:space\.bilibili\.com|docworkbox\.com)/);
  const css=file('app.css');
  assert.ok(css.includes('.doc-links')&&css.includes('.doc-link'));
  assert.match(css,/@media\s*\(max-width:530px\)[\s\S]*\.doc-links/);
});
test('a blocked Doc browser request gives plain guidance without invoking another browser',async()=>{
  const {requests,$,replies}=boot();await settle();requests.length=0;
  replies.docHomepage=()=>({ok:false,error:'CANCELLED'});
  $('doc-home').events.click({isTrusted:true});await settle();
  assert.match($('notice').textContent,/默认浏览器/);
  assert.equal(requests.length,1);
});
test('Windows shortcuts use only fixed Settings destinations, never audio changes',async()=>{
  const {requests,$,replies}=boot();await settle();requests.length=0;
  await $('open-guide').emit();
  for(const [id,name] of [['guide-bt','settingsBluetooth'],['guide-mic','settingsMicrophone'],['guide-sound','settingsSound']]){
    replies[name]=()=>({opened:true});
    await $(id).emit();
    assert.deepEqual(requests.find(x=>x.action===name)?.args,{});
  }
  const native=file('../Desk.cs');
  assert.deepEqual(Array.from(native.matchAll(/"(ms-settings:[a-z-]+)"/g),m=>m[1]).sort(),
    ['ms-settings:bluetooth','ms-settings:privacy-microphone','ms-settings:sound']);
  assert.equal(requests.filter(r=>!r.action.startsWith('settings') && r.action!=='status').length,0);
  assert.equal(requests.filter(r=>r.action==='settings').length,0);
});
test('Codex plugin setup requires distinct generation, native consent and review',async()=>{
  const {requests,$,nav,replies}=boot();await settle();await nav.keys.emit();
  assert.ok(ids.includes('codex-plugin') && ids.includes('plugin-apply'));
  assert.ok(!requests.some(x=>x.action.startsWith('codexPlugin')));
  replies.codexPlugin=()=>({directory:'C:\\Test\\Catalog',direct:true,manual:"codex plugin marketplace add 'C:\\Test\\Catalog'\nif ($LASTEXITCODE -eq 0) { codex plugin add orbit-signals@orbitdesk-local }\n"});
  replies.codexPluginAdd=()=>({installed:true});replies.codexPluginRemove=()=>({installed:false});
  await $('codex-plugin').emit();
  assert.equal($('plugin-guide').open,true);
  assert.equal($('plugin-apply').hidden,false);
  assert.ok(!requests.some(x=>x.action==='codexPluginAdd'));
  assert.match($('plugin-script').value,/orbit-signals@orbitdesk-local/);
  await $('plugin-apply').emit();
  assert.match($('plugin-feedback').textContent,/审阅/);
  assert.deepEqual(requests.find(x=>x.action==='codexPluginAdd').args,{});
  await $('plugin-remove').emit();
  assert.match($('plugin-feedback').textContent,/移除/);
  assert.ok(!requests.some(x=>x.action==='settings'));
  await $('plugin-close').emit();
  assert.equal($('plugin-guide').open,false);
  assert.match(file('../Desk.cs'),/action=="codexPluginAdd"[\s\S]{0,350}if\(!ConfirmDecision\(action\)\)return Error\("CANCELLED"\)[\s\S]{0,120}confirmed/);
});
test('manual fallback never calls CLI and cannot approve hooks',async()=>{
  const {requests,$,nav,replies}=boot();await settle();await nav.keys.emit();
  replies.codexPlugin=()=>({directory:'C:\\A',direct:false,manual:"codex plugin marketplace add 'C:\\A'\nif ($LASTEXITCODE -eq 0) { codex plugin add orbit-signals@orbitdesk-local }\n"});
  await $('codex-plugin').emit();
  assert.equal($('plugin-apply').hidden,true);assert.equal($('plugin-apply').disabled,true);
  assert.equal($('plugin-remove').hidden,true);assert.equal($('plugin-remove').disabled,true);
  assert.match($('plugin-feedback').textContent,/手动/);
  assert.equal(requests.filter(r=>r.action.startsWith('codexPlugin')).length,1);
  assert.doesNotMatch(markup,/bypass-hook|force-enable/);
});
test('Dot explains suspended standby instead of suggesting a retry after unreadable settings',async()=>{
  const {data,nav,$,poll}=boot();await settle();await nav.voice.emit();
  Object.assign(data.voice,{bound:true,running:true,state:'SETTINGS_UNAVAILABLE'});
  await poll();
  assert.match($('listen-state').textContent,/设置异常/);
  assert.match($('voice-guide').textContent,/暂停待机/);
  assert.match($('voice-guide').textContent,/重新保存/);
});
test('a competing stream identifies the dock input or playback path and clears on resume',async()=>{
  const {data,$,poll}=boot();await settle();
  Object.assign(data.dock,{online:true,safe:true,mic:'ready',speaker:'ready'});
  Object.assign(data.voice,{running:true,bound:true,web:true,fresh:true,hits:21});
  for(const [state,part] of [['MIC_BUSY','桌搭麦克风'],['AUDIO_BUSY','桌搭扬声器']]){
    data.voice.state=state;await poll();
    for(const id of ['hero-title','voice-guide','voice-detail','listen-state'])
      assert.match($(id).textContent,new RegExp(part),id+' '+state);
    assert.doesNotMatch($('voice-detail').textContent,/命中|21 次/);
    assert.match($('hero-body').textContent,/自动/);
    if(state==='MIC_BUSY')assert.match($('hero-body').textContent,/其他麦克风/);
  }
  for(const [state,part] of [['OTHER_INPUT','其他麦克风'],['OTHER_OUTPUT','其他播放设备']]){
    data.voice.state=state;await poll();
    assert.match($('hero-body').textContent,new RegExp(part));
    assert.doesNotMatch($('listen-state').textContent,/占用/);
  }
  data.voice.state='LOCAL_KEYWORD';await poll();
  assert.doesNotMatch($('voice-detail').textContent,/占用/);
  assert.match($('voice-detail').textContent,/21 次/);
});
test('Dot distinguishes a dropped pair from capture ownership and never infers power off',async()=>{
  const {data,nav,$,poll}=boot();await settle();await nav.voice.emit();
  Object.assign(data.voice,{running:true,last_trigger:'KEYWORD',state:'LOCAL_KEYWORD',last_result:'ROUTE_CONFLICT'});
  for(const [issue,word] of Object.entries({PORTS_LOST:'同时离线',INPUT_BUSY:'其他程序',OUTPUT_BUSY:'其他程序',
    INPUT_CHANGED:'其他输入',OUTPUT_CHANGED:'其他输出',DEFAULT:'默认',LOCK:'锁屏',MULTIPLE:'多个',SPEAKER_LOST:'扬声器',
    MIC_LOST:'麦克风',IN_USE:'占用',METER:'确认',private:'普通播放'})){
    data.voice.attempt={issue,finish:10609,result:'ROUTE_CONFLICT',signal:1125,ui:1125};
    await poll();
    assert.match($('call-note').textContent,new RegExp(word),issue);
    assert.doesNotMatch($('call-note').textContent,/已关机|没电|private/);
  }
  for(const [first,word] of [['MIC_LOST','先检测到麦克风'],['SPEAKER_LOST','先检测到扬声器'],['other','同时离线']]){
    data.voice.attempt={result:'ROUTE_CONFLICT',issue:'PORTS_LOST',first_issue:first,finish:10609,signal:1125,ui:1125,duplex:1125};
    await poll();
    assert.match($('call-note').textContent,new RegExp(word),first);
    assert.doesNotMatch($('call-note').textContent,/已关机|没电|other/);
  }
  data.voice.attempt={result:'ENDED',issue:'PORTS_LOST',finish:10609,signal:1125,ui:1125};
  await poll();
  assert.doesNotMatch($('call-note').textContent,/离线/);
});
test('Dot briefly explains non-triggering local sound only while wake mode is current',async()=>{
  const {data,nav,$,poll}=boot();await settle();await nav.voice.emit();
  const active={bound:true,fresh:true,running:true,web:true,state:'LOCAL_KEYWORD',hint:'SOUND'};
  Object.assign(data.dock,{online:true,safe:true});
  data.settings.quietStandby=false;
  for(const [hint,label] of [['SOUND','有声音'],['ENDING','末尾'],['SIMILAR','近音']]){
    data.voice={...active,hint};await poll();
    assert.equal($('wake-feedback').hidden,false);
    assert.match($('wake-feedback').textContent,new RegExp(label));
  }
  for(const change of [{hint:'private'},{hint:'constructor'},{hint:null},{state:'BUTTON_READY'},
                        {state:'SPEAKING'},{running:false},{fresh:false},{bound:false},{panel_only:true}]){
    data.voice={...active,...change};await poll();
    assert.equal($('wake-feedback').hidden,true);
    assert.equal($('wake-feedback').textContent,'');
  }
  data.voice=active;data.settings.quietStandby=true;await poll();
  assert.equal($('wake-feedback').hidden,true);
});
test('Dot explains fixed local route failures without copying browser labels',async()=>{
  const {data,nav,$,poll}=boot();await settle();await nav.voice.emit();
  Object.assign(data.voice,{running:true,last_trigger:'KEYWORD',state:'LOCAL_KEYWORD'});
  for(const [reason,word] of Object.entries({WEB_MULTIPLE:'多个',WEB_PAIR:'音频',WEB_INPUT:'麦克风',
     WEB_OUTPUT:'扬声器',WEB_LABELS:'名称',WEB_ROUTE:'音频',DIFFERENT_PAGE:'变化',
     AMBIGUOUS:'多个',NO_DOT_CALL:'昵称',IN_USE:'通话',STALE:'超时',HOST_TIMEOUT:'响应'})){
    data.voice.attempt={result:reason,finish:140};
    data.voice.last_result=reason;
    await poll();
    assert.match($('call-note').textContent,new RegExp(word),reason);
    assert.notEqual($('check-last').textContent,'暂无已知结果');
    assert.equal($('timing-dial').textContent,'—');
  }
});
test('a verified media key stop never looks like a normal end or a ready second call',async()=>{
  const {data,nav,$,poll}=boot();await settle();await nav.voice.emit();
  const exact={dial:112,capture:241,ui:808,duplex:400,signal:981,finish:3418,result:'STOPPED',end_source:'KEY'};
  Object.assign(data.voice,{state:'STOPPED',running:true,last_trigger:'KEY',attempt:{...exact}});
  await poll();
  assert.match($('call-outcome').textContent,/已停止/);
  assert.match($('call-note').textContent,/媒体键.*挂断/);
  assert.doesNotMatch($('call-note').textContent,/已就绪|已恢复|已连接|立即|已关机/);
  for(const changed of [{end_source:'private'},{end_source:null},{result:'ENDED'},{result:'ROUTE_CONFLICT'},
                       {signal:-1},{capture:undefined},{ui:4000},{duplex:1200},{finish:null}]) {
    data.voice.attempt={...exact,...changed};await poll();
    assert.doesNotMatch($('call-note').textContent,/媒体键.*挂断|private/);
  }
});
test('a shown call panel never claims that the dock has captured audio',async()=>{
  const {data,$,poll}=boot();await settle();
  data.dock={...data.dock,online:true,safe:true};
  data.voice={...data.voice,bound:true,running:true,fresh:true,web:true,state:'WAIT_FOR_USER_CALL',
    last_trigger:'KEYWORD',attempt:{dial:296,ui:1031},duplex:1,output_signal:1};
  await poll();
  assert.match($('call-note').textContent,/通话界面.*等待.*收音/);
  assert.match($('hero-title').textContent,/等待.*收音/);
  assert.doesNotMatch($('hero-title').textContent,/通话中/);
  Object.assign(data.voice,{state:'MIC_ONLY',attempt:{dial:296,ui:1031,capture:1421}});
  await poll();
  assert.match($('call-note').textContent,/已.*收音.*等待.*播放/);
  Object.assign(data.voice,{state:'NO_CALL',last_result:'NO_CALL',attempt:{dial:296,ui:1031,finish:22531,result:'NO_CALL'}});
  await poll();
  assert.match($('call-note').textContent,/通话界面.*未.*收音/);
  assert.doesNotMatch($('call-note').textContent,/权限|已接通/);
  for(const [phase,copy] of [['NOT_ASKED','未请求'],['PENDING','没有完成'],['BUSY','正忙'],['MISSING','未找到'],
    ['DENIED','拒绝'],['OPENED','Windows'],['FAILED','收音失败']]){
    data.voice.attempt.capture_status=phase;
    await poll();assert.ok($('call-note').textContent.includes(copy),phase);
  }
  data.voice.attempt.capture_status='<details>';await poll();
  assert.doesNotMatch($('call-note').textContent,/details/);
  data.voice.attempt={dial:111,ui:'bad',finish:22531,result:'NO_CALL'};
  await poll();
  assert.doesNotMatch($('call-note').textContent,/通话界面已/);
});
test('last Dot attempt shows only recorded stages, separate from cumulative counters',async()=>{
  const {data,nav,$,poll}=boot();await settle();await nav.voice.emit();
  assert.equal($('call-trace').hidden,true);
  Object.assign(data.voice,{state:'LOCAL_KEYWORD',running:true,last_trigger:'KEYWORD',output_signal:2,
    attempt:{dial:30,capture:710,ui:820,duplex:1710,signal:2041,finish:5400,result:'ENDED'}});
  await poll();
  assert.equal($('call-trace').hidden,false);
  assert.match($('call-outcome').textContent,/已结束/);
  assert.equal($('timing-dial').textContent,'30 毫秒');
  assert.equal($('timing-signal').textContent,'2.04 秒');
  assert.match($('call-note').textContent,/信号/);
  Object.assign(data.voice,{last_trigger:'KEY',attempt:{result:'DIAL_REFUSED',finish:650}});
  await poll();
  assert.equal($('timing-signal').textContent,'—');
  assert.equal($('timing-dial').textContent,'—');
  assert.match($('call-outcome').textContent,/未能拨号/);
  assert.match($('call-note').textContent,/昵称|通话入口/);
  data.voice.attempt={signal:'<bad>',result:'<bad>',finish:-2};
  await poll();
  assert.equal($('timing-signal').textContent,'—');
  assert.doesNotMatch($('call-outcome').textContent,/<bad>/);
});
test('Android is opt in and its link never grants Windows device or storage access',async()=>{
  const {data,nav,$,requests,replies,poll}=boot();await settle();
  await nav.devices.emit();await poll();
  assert.ok(ids.includes('phone-bridge'));
  assert.ok(!requests.some(x=>['listPhones','linkPhone'].includes(x.action)));
  await $('check-band').emit();
  assert.equal($('install').disabled,false);
  const phone_id='11223344eeffda22';
  replies.listPhones=()=>({phones:[{phone_id,name:'<b>电话</b>'},{phone_id:'bad',name:'拒绝'}]});
  replies.linkPhone=()=>{
    data.band.link={route:'phone',state:'ACK',running:true,ack:2,version:10,assets:true,frames:18,light:'held',fresh:true};
    return {phone_link:true};
  };
  await $('scan-phones').emit();
  assert.equal($('phone-choice').children.length,2);
  assert.equal($('phone-choice').value,'');
  assert.equal($('link-phone').disabled,true);
  $('phone-choice').value='0000000000000000';await $('phone-choice').emit('change');
  assert.equal($('link-phone').disabled,true);
  $('phone-choice').value=phone_id;await $('phone-choice').emit('change');await $('link-phone').emit();
  assert.deepEqual(requests.find(x=>x.action==='linkPhone').args,{phone_id});
  assert.match($('link-title').textContent,/手机/);
  assert.match($('band-detail').textContent,/手机/);
  assert.match($('phone-note').textContent,/结束联动/);
  assert.equal($('auth-state').textContent,'待验证');
  assert.equal($('install').disabled,true);
  assert.ok(!ids.includes('upgrade-preview'));
  assert.equal($('scan-phones').disabled,true);
  assert.equal($('send-states').children[0].disabled,false);
  await nav.faces.emit();
  assert.match($('pack-sync-text').textContent,/手机/);
  assert.equal($('send-pack').disabled,true);
  await nav.devices.emit();
  replies.unlinkBand=()=>{data.band.link={running:false,route:'phone',state:'OFF'};return {};};
  await $('unlink-band').emit();
  assert.equal($('install').disabled,true);
  assert.equal($('link-phone').disabled,true);
  assert.equal($('phone-choice').value,'');
  assert.ok(!requests.some(x=>['openBand','installBand','linkBand','start','syncPack'].includes(x.action)));
});
test('phone list excludes ambiguous choices, failures are stated and the native app requests confirmation',async()=>{
  const {nav,$,replies,data,poll}=boot();await settle();await nav.devices.emit();
  const phone_id='1111111122222222';
  replies.listPhones=()=>({phones:[{phone_id,name:'小明'},{phone_id,name:'小丽'},
    {phone_id:'3333333344444444',name:'PHONE'},{phone_id:'aaaaaaaaaaaaaaaa',name:'phone'}]});
  await $('scan-phones').emit();
  assert.match($('phone-note').textContent,/未找到/);
  assert.equal($('phone-choice').disabled,true);
  data.band.link={running:false,route:'phone',state:'ERROR',error:'PHONE_HANDSHAKE'};await poll();
  assert.match($('link-guide').textContent,/手机/);
  const host=file('../Desk.cs');
  assert.match(host,/if\(action=="linkPhone"\)[\s\S]{1,400}ConfirmDecision\(action,"",observeOnly\)[\s\S]{1,120}confirmed/);
  assert.match(host,/"listPhones"/);
});
test('Dot is the generic assistant name, the legacy nickname is never used as product copy',()=>{
  assert.ok(!/mimi|咪咪|米米|小咪/i.test(markup+js));
  assert.ok(!/8352/.test(markup+js));
  assert.match(markup,/id="dock-jump"[^>]*data-section="audio-settings"/);
  assert.match(markup,/id="audio-settings"/);
  assert.match(markup,/Dot 通话/);
  for(const part of ['Setup.cs','BindingHeader.cs','Voice.cs','identity.js','dot-session.js']){
    const source=file('../../work/ptt/webdot/'+part);
    assert.ok(!/["'][^"'\r\n]*Mimi|咪咪|米米|小咪/i.test(source),part);
  }
});
test('new owner explicitly selects one of the paired docks and has to confirm a separate binding',async()=>{
  const {data,nav,$,requests,replies,poll}=boot();await settle();
  data.dock={online:false,safe:false,suffix:null};await poll();await nav.devices.emit();
  assert.equal($('reconnect').disabled,true);assert.equal($('setup').disabled,true);
  assert.equal($('voice-dock').hidden,false);
  assert.equal($('dock-badge').textContent,'待选择');
  replies.listDocks=()=>({docks:[{suffix:'0000',state:'duplicate'},{suffix:'01AF',state:'offline'},
    {suffix:'<bad>',state:'online'},{suffix:'7234',state:'incomplete'}]});
  replies.selectDock=({suffix})=>{data.dock.suffix=suffix;return {suffix};};
  await $('scan-docks').emit();
  assert.equal($('dock-choice').children.length,4);
  assert.equal($('choose-dock').disabled,true);
  for(const bad of ['0000','7234','1234','<bad>']){
    $('dock-choice').value=bad;await $('dock-choice').emit('change');
    assert.equal($('choose-dock').disabled,true);
  }
  $('dock-choice').value='01AF';await $('dock-choice').emit('change');await $('choose-dock').emit();
  assert.equal(requests.find(x=>x.action==='selectDock').args.suffix,'01AF');
  assert.match($('dock-title').textContent,/01AF/);
  assert.equal($('setup').disabled,false);
  assert.ok(!requests.some(x=>['setupDot','start','reconnect','settings'].includes(x.action)));
  data.voice.bound=true;await poll();
  assert.equal($('choose-dock').disabled,true);
  assert.match($('dock-explain').textContent,/解除/);
  assert.equal($('reconnect').disabled,false);
});
test('new owners can set their own wake word without changing the Dot name or granting mic access',async()=>{
  const {$,nav,data,requests,poll}=boot();await settle();await nav.keys.emit();
  $('keyword').value='你好，青禾';await $('keyword').emit('change');await $('save').emit();
  assert.deepEqual(requests.find(r=>r.action==='settings')?.args,{keyword:'你好青禾',key:'none',autostart:false});
  assert.equal(requests.some(r=>r.action==='start'),false);
  data.voice={...data.voice,bound:true,state:'LOCAL_KEYWORD',running:true};await poll();
  assert.equal($('phrase').textContent,'你好，青禾');
  for(const word of ['大西瓜','咪咪']){
    $('keyword').value=word;await $('keyword').emit('change');await $('save').emit();
    assert.equal(requests.filter(r=>r.action==='settings').at(-1).args.keyword,word);
  }
  $('keyword').value='测';await $('keyword').emit('change');await $('save').emit();
  assert.equal(requests.filter(r=>r.action==='settings').length,3);
});
test('return time appears only after release and a new ready marker',async()=>{
  const {data,$,poll}=boot();await settle();
  const ready={bound:true,fresh:true,running:true,web:true,state:'LOCAL_KEYWORD',
      last_result:'ENDED',setup:{page:375,ready:820,resume:1650}};
  data.settings.quietStandby=false;
  data.dock={...data.dock,online:true,safe:true};
  data.voice=ready;await poll();
  assert.match($('setup-elapsed').textContent,/恢复.*1\.65 秒/);
  for(const [dual,ok] of [[1860,true],[false,false],[98777,false],[1500,false]]){
    data.voice={...ready,dual_ready:true,idle_media:true,setup:{...ready.setup,dual}};await poll();
    assert.equal(/双待.*1\.86 秒/.test($('setup-elapsed').textContent),ok);
  }
  for(const patch of [{last_result:'MEDIA_LOST'},{state:'RELEASING'},{fresh:false},
    {setup:{page:375,ready:820,resume:2}},{setup:{page:375,ready:820,resume:true}}]){
    data.voice={...ready,...patch};await poll();
    assert.doesNotMatch($('setup-elapsed').textContent,/恢复/);
  }
});
test('ready timing distinguishes an idle handoff from a fresh page without rendering raw reasons',async()=>{
  const {data,$,poll}=boot();await settle();
  const ready={bound:true,fresh:true,running:true,web:true,state:'LOCAL_KEYWORD',last_result:'ENDED'};
  data.settings.quietStandby=false;
  data.dock={...data.dock,online:true,safe:true};
  for(const [code,detail] of [['IDLE','页面已复用'],['ZERO','静音播放已释放'],['FRESH','通话页已刷新'],['PLAYBACK','播放仍在占用'],
     ['TRACK','麦克风轨道'],['BUTTON','通话入口'],['DRAIN','音频资源未完全释放'],
     ['UI','通话界面'],['SIGNAL','双向音频'],['RESET','页面重新核验'],['LIMIT','复用上限']]){
    data.voice={...ready,setup:{page:385,ready:890,resume:1680,handoff:code}};await poll();
    assert.ok($('setup-elapsed').textContent.includes(detail),code);
  }
  for (const handoff of ['private note',['ZERO'],'__proto__','constructor',false,{},true]){
    data.voice={...ready,setup:{page:385,ready:890,resume:1680,handoff}};await poll();
    assert.doesNotMatch($('setup-elapsed').textContent,/静音播放|private|constructor|proto|Object/);
  }
  for (const patch of [{last_result:'STOPPED'},{state:'RELEASING'},{fresh:false}]){
    data.voice={...ready,...patch,setup:{page:385,ready:890,resume:1680,handoff:'PLAYBACK'}};await poll();
    assert.doesNotMatch($('setup-elapsed').textContent,/播放仍在占用/);
  }
});
test('the passive retry gap is visible without inviting a call or reporting the final load as the full wait',async()=>{
  const {data,$,poll}=boot();await settle();
  const v={bound:true,fresh:true,running:true,web:true,state:'LOCAL_KEYWORD'};
  const a={page:4734,ready:5922,total:304019,retries:7};
  data.settings.quietStandby=false;
  data.dock={...data.dock,online:true,safe:true};
  data.voice={...v,state:'PAGE_CERTIFICATE',last_result:'ENDED'};await poll();
  assert.match($('listen-state').textContent,/证书/);
  assert.match($('voice-guide').textContent,/代理/);
  assert.doesNotMatch($('wake-now').textContent,/可以唤醒/);
  data.voice={...v,state:'CONNECTING_DOT',last_result:'ENDED'};await poll();
  assert.doesNotMatch($('voice-detail').textContent,/释放/);
  data.voice={...v,state:'PAGE_NETWORK'};await poll();
  assert.match($('listen-state').textContent,/页面/);
  assert.match($('voice-guide').textContent,/自动重试/);
  assert.doesNotMatch($('wake-now').textContent,/可以唤醒/);
  data.voice={...v,setup:a};await poll();
  assert.match($('setup-elapsed').textContent,/7 次.*304\.02 秒.*5\.92 秒/);
  for(const patch of [{total:1},{total:3600001},{retries:true},{retries:0},{retries:1000}]){
    data.voice={...v,setup:{...a,...patch}};await poll();
    assert.doesNotMatch($('setup-elapsed').textContent,/重试/);
  }
  data.voice={...v,last_result:'ENDED',setup:{...a,resume:11250,handoff:'RETRY',total:9630,retries:1}};await poll();
  assert.match($('setup-elapsed').textContent,/11\.25 秒.*重试.*1 次/);
  data.voice.fresh=false;await poll();assert.equal($('setup-elapsed').textContent,'');
});
test('standby timings refer to the current paired and confirmed mode only',async()=>{
  const {data,$,poll}=boot();await settle();
  const ready={bound:true,fresh:true,running:true,web:true,state:'LOCAL_KEYWORD',
      setup:{page:1506,ready:1824,extra:'private'}};
  data.settings.quietStandby=false;
  const audio={...data.dock,online:true,safe:true};
  data.voice=ready; data.dock=audio; await poll();
  const msg=$('setup-elapsed');
  assert.equal(msg.hidden,false);
  assert.match(msg.textContent,/本地监听.*1\.82 秒.*Dot.*1\.51 秒/);
  assert.doesNotMatch(msg.textContent,/private|接通/);
  for(const [change,dock] of [[{fresh:false},{}],[{bound:false},{}],[{running:false},{}],
      [{web:false},{}],[{panel_only:true},{}],[{state:'CONNECTING_DOT'},{}],[{state:'BUTTON_READY'},{}],
      [{state:'DOCK_OFFLINE'},{}],[{state:'LISTENING'},{}],[{setup:{page:120,ready:45}},{}],
      [{setup:{page:120,ready:90001}},{}],[{setup:{page:0,ready:true}},{}],
      [{},{safe:false}],[{},{online:false}],[{},{suffix:null}]]){
    data.voice={...ready,...change};data.dock={...audio,...dock};await poll();
    assert.equal(msg.hidden,true);
    assert.equal(msg.textContent,'');
  }
  data.settings.quietStandby=true;
  data.voice={...ready,state:'BUTTON_READY',setup:{page:511,ready:881}};data.dock=audio;await poll();
  assert.match(msg.textContent,/手动待机.*881 毫秒.*511 毫秒/);
  assert.doesNotMatch(msg.textContent,/本地监听|接通|已按/);
});
test('dual standby needs a fresh primed pair and tells the user when a player owns the key',async()=>{
  const {data,$,poll}=boot();await settle();
  Object.assign(data.settings,{keyword:'你好星眸',key:'call'});
  Object.assign(data.dock,{online:true,safe:true,mic:'ready',speaker:'ready'});
  Object.assign(data.voice,{running:true,bound:true,web:true,fresh:true,state:'LOCAL_KEYWORD',
    key_action:'call',key_status:'READY',key_hits:2,hits:1,dual_ready:true});
  await poll();
  assert.match($('hero-body').textContent,/你好，星眸.*短按/);
  assert.match($('key-availability').textContent,/双待.*2 次/);
  assert.match($('voice-detail').textContent,/按键.*2 次/);
  data.voice.key_status='WAIT_MEDIA';await poll();
  assert.doesNotMatch($('hero-body').textContent,/短按/);
  assert.match($('key-activity').textContent,/唤醒词/);
  assert.doesNotMatch($('key-availability').textContent,/双待/);
  for (const change of [{fresh:false},{running:false},{web:false},{key_action:'hangup'},{dual_ready:false},{dual_ready:1}]){
    const saved={...data.voice,key_status:'READY'};Object.assign(data.voice,saved,change);await poll();
    assert.doesNotMatch($('hero-body').textContent,/短按/);
    assert.doesNotMatch($('key-availability').textContent,/双待/);
    Object.assign(data.voice,saved);
  }
});
test('local checks never require a loaded Dot document, and cannot race a call',async()=>{
  const {nav,$,data,poll,replies,requests}=boot();await settle();await nav.keys.emit();
  replies.testKey=()=>({button:'PLAY'});
  replies.testWord=()=>({detected:true});
  for(const state of ['STARTING','CONNECTING_DOT','PAGE_NETWORK','PAGE_CERTIFICATE','HOST_TIMEOUT','NOT_READY','NOT_BOUND','BUTTON_READY','LOCAL_KEYWORD']){
    Object.assign(data.voice,{running:true,web:state!=='STARTING',fresh:true,state,bound:state!=='NOT_BOUND',local_checks:true,key_test_supported:true});
    await poll();
    assert.ok(!$('test-key').disabled,state);
    assert.ok(!$('test-word').disabled,state);
  }
  await $('test-key').events.click({isTrusted:true});await settle();
  assert.ok(requests.some(m=>m.action==='testKey'));
  await $('test-word').emit();
  assert.ok(requests.some(m=>m.action==='testWord'));
  assert.deepEqual(requests.filter(m=>['dial','start','stop','setupDot','settings'].includes(m.action)),[]);
  for(const state of ['DIALING','LISTENING','SPEAKING','RELEASING']){
    data.voice.state=state;await poll();
    for(const id of ['test-key','test-word'])assert.ok($(id).disabled,state);
  }
});
test('knows English and mixed phrases, preserving English boundaries and no restart',async()=>{
  const {nav,$,data,poll,requests}=boot();await settle();await nav.keys.emit();
  Object.assign(data.voice,{running:true,web:true,fresh:true,bound:true,state:'LOCAL_KEYWORD',local_checks:true,key_test_supported:true});
  await poll();
  for(const [typed,word] of [[' Hey,   Dot ','Hey Dot'],['你好， Dot','你好 Dot'],['Hello Mimi','Hello Mimi'],['你 好，星 眸','你好星眸']]){
    $('keyword').value=typed;await $('keyword').emit('input');await $('save').emit();
    assert.equal(requests.filter(m=>m.action==='settings').at(-1)?.args.keyword,word,typed);
    if(/[a-z]/i.test(word))assert.equal($('keyword').value,word);
  }
  for(const typed of ['Hey! Dot','@WAKE','Hi/Name','Hello 222','你']){
    $('keyword').value=typed;await $('keyword').emit('input');
    assert.ok($('test-word').disabled,typed);
  }
  assert.deepEqual(requests.filter(m=>['start','stop','dial','setupDot'].includes(m.action)),[]);
});
test('key test is a foreground user choice and cannot set preferences, call, or arm a word test',async()=>{
  const {nav,$,data,poll,requests,replies,hostMessage}=boot();await settle();await nav.keys.emit();
  data.settings.key='call';
  Object.assign(data.voice,{running:true,bound:true,web:true,fresh:true,state:'LOCAL_KEYWORD',key_action:'call',key_status:'READY',key_hits:0});
  await poll();
  assert.ok($('test-key').disabled);
  assert.match($('key-result').textContent,/旧版/);
  assert.doesNotMatch($('key-availability').textContent,/可接收/);
  assert.match($('key-availability').textContent,/等待.*发起通话.*0 次/);
  data.voice.key_test_supported=true;await poll();
  assert.ok(!$('test-key').disabled);
  await $('test-key').events.click({isTrusted:false});await settle();
  assert.equal(requests.filter(r=>r.action==='testKey').length,0);
  replies.testKey=()=>({defer:true});
  const run=$('test-key').events.click({isTrusted:true});await settle();
  const q=requests.find(r=>r.action==='testKey');
  assert.deepEqual(q.args,{});
  assert.ok($('test-key').hidden && !$('cancel-key').hidden);
  assert.doesNotMatch($('key-result').textContent,/请短按/);
  hostMessage({event:'keyReady'});await settle();
  assert.match($('key-result').textContent,/请短按.*15 秒/);
  hostMessage({id:q.id,ok:true,button:'PAUSE'});await run;await settle();
  assert.match($('key-result').textContent,/收到.*暂停.*未拨号/);
  assert.ok(!$('test-key').hidden && $('cancel-key').hidden);
  for(const [code,re] of [['PLAY',/播放.*未拨号/],['BUSY',/占用/],['TIMEOUT',/未收到/],['LOST',/中断/],['private',/未能确认/]]){
    replies.testKey=()=>({button:code});
    await $('test-key').events.click({isTrusted:true});await settle();
    assert.match($('key-result').textContent,re);
    assert.doesNotMatch($('key-result').textContent,/private/);
  }
  data.voice.key_status='PLAY_ONLY';await poll();
  assert.match($('key-availability').textContent,/播放/);
  assert.ok(!requests.some(x=>['setupDot','start','stop','dial','settings','testWord','setMotion','sendFace'].includes(x.action)));
});

test('key test is revocable on navigation and blocked while calling or missing the selected dock',async()=>{
  const {nav,$,data,poll,requests,replies,hostMessage}=boot();await settle();await nav.keys.emit();
  for(const [v,d] of [[{running:true,state:'SPEAKING',key_test_supported:true},{}],[{running:false},{safe:false}],[{running:false},{online:false}]]){
    Object.assign(data.voice,v);Object.assign(data.dock,{safe:true,online:true},d);await poll();
    assert.ok($('test-key').disabled);
    await $('test-key').events.click({isTrusted:true});await settle();
  }
  assert.ok(!requests.some(r=>r.action==='testKey'));
  data.dock.online=true;await poll();
  assert.ok(!$('test-key').disabled);
  replies.testKey=()=>({defer:true});
  const run=$('test-key').events.click({isTrusted:true});await settle();
  const q=requests.find(r=>r.action==='testKey');
  await nav.overview.emit();await settle();
  assert.ok(requests.some(r=>r.action==='cancelKey'));
  hostMessage({event:'keyReady'});hostMessage({id:q.id,ok:true,button:'PAUSE'});await run;await settle();
  assert.match($('key-result').textContent,/取消/);
  assert.doesNotMatch($('key-result').textContent,/请短按|已收到/);
});

test('the selected desk, current session and live key must agree before prompting for a press',async()=>{
  const {data,$,poll}=boot();await settle();
  data.settings.key='call';data.settings.quietStandby=true;
  const ready={running:true,bound:true,web:true,fresh:true,state:'BUTTON_READY',key_status:'READY',key_action:'call'};
  const audio={...data.dock};
  for(const [v,d] of [[{fresh:false},{}],[{web:false},{}],[{bound:false},{}],
    [{state:'DOCK_OFFLINE'},{}],[{state:'LOGIN_REQUIRED'},{}],[{state:'DIALING'},{}],
    [{},{online:false,safe:false}],[{},{safe:false}],[{},{suffix:null}]]){
    data.voice={...ready,...v};data.dock={...audio,...d};await poll();
    assert.doesNotMatch($('key-activity').textContent,/短按|可接收/);
    assert.doesNotMatch($('hero-body').textContent,/短按/);
    assert.notEqual($('voice-badge').dataset.tone,'ok');
  }
  data.dock=audio;data.voice=ready;await poll();
  assert.match($('key-activity').textContent,/等待接收/);
  data.settings.key='face';data.voice.key_action='face';await poll();
  assert.match($('key-activity').textContent,/联动/);
  assert.doesNotMatch($('key-activity').textContent,/短按可切换/);
  data.band.link={running:true,fresh:true,ack:1,state:'ACK'};await poll();
  assert.match($('key-activity').textContent,/短按可切换/);
  data.band.link.last_event='hide';await poll();
  assert.doesNotMatch($('key-activity').textContent,/短按可切换/);
});

test('the function key follows the actual receiver and yields to other players',async()=>{
  const {$,nav,data,requests,poll}=boot();await settle();await nav.voice.emit();
  data.settings={...data.settings,key:'toggle',quietStandby:true};
  Object.assign(data.voice,{running:true,bound:true,web:true,fresh:true,state:'BUTTON_READY',key_action:'call',key_status:'WAIT_MEDIA'});
  await poll();
  assert.match($('listen-state').textContent,/托盘/);
  assert.match($('key-activity').textContent,/播放|媒体/);
  assert.match($('check-key').textContent,/等/);
  assert.doesNotMatch($('voice-guide').textContent,/按键呼叫/);
  data.voice.key_status='READY';await poll();
  assert.match($('listen-state').textContent,/按键待机/);
  assert.match($('key-activity').textContent,/发起/);
  assert.match($('check-key').textContent,/接收/);
  data.voice.key_status='UNAVAILABLE';await poll();
  assert.match($('listen-state').textContent,/托盘/);
  assert.match($('key-activity').textContent,/无法接收/);
  data.voice.key_status='READY';data.voice.key_action='hangup';data.voice.state='LISTENING';await poll();
  assert.match($('key-activity').textContent,/挂断/);
  assert.doesNotMatch($('key-activity').textContent,/发起/);
  data.voice.key_status='private';await poll();
  assert.doesNotMatch($('check-key').textContent,/private/);
  data.voice.key_status='READY';data.voice.running=false;await poll();
  assert.doesNotMatch($('key-activity').textContent,/可接收/);
  assert.equal($('check-key').textContent,'未启动');
  assert.equal(requests.filter(m=>m.action!=='status').length,0);
});
test('key feedback distinguishes delivery, tone and call, with no acoustic trigger',async()=>{
  const {nav,$,requests,data,poll}=boot();await settle();await nav.keys.emit();
  Object.assign(data.settings,{key:'call'});
  Object.assign(data.dock,{online:true,safe:true,mic:'ready',speaker:'ready'});
  Object.assign(data.voice,{running:true,bound:true,web:true,fresh:true,state:'LOCAL_KEYWORD',hint:'SOUND',
    key_action:'call',key_status:'READY',dual_ready:true,key_hits:0,key_event_at:Math.floor(Date.now()/1000)});
  await poll();
  const read=()=>$('key-receipt').textContent;
  assert.doesNotMatch(read(),/已收到/);
  data.voice.key_event='PLAY_ONLY';await poll();
  assert.match(read(),/播放.*未触发/);
  data.voice.key_event='PLAY';data.voice.key_tone='sent';await poll();
  assert.match(read(),/播放.*提示音已播放/);
  delete data.voice.key_tone;
  data.voice.key_event='PAUSE_SEEN';await poll();
  assert.match(read(),/暂停.*未确认/);
  data.voice.key_event='PAUSE';data.voice.key_tone='sent';await poll();
  assert.match(read(),/暂停.*提示音已播放/);
  assert.doesNotMatch(read(),/通话已接通/);
  data.voice.key_tone='unavailable';await poll();
  assert.match(read(),/提示音未播放/);
  data.voice.fresh=false;await poll();assert.doesNotMatch(read(),/暂停/);
  assert.deepEqual(requests.filter(x=>x.action!=='status'),[]);
});
test('longer reply wait is explicit, optional and does not call Dot',async()=>{
  const {nav,$,requests,data,poll}=boot();await settle();await nav.keys.emit();
  assert.ok(ids.includes('long-reply-wait'));
  const toggle=$('long-reply-wait');assert.equal(toggle.checked,false);
  toggle.checked=true;await toggle.emit('change');await $('save').emit();
  assert.equal(requests.filter(r=>r.action==='settings').at(-1).args.longReplyWait,true);
  data.settings.longReplyWait=true;await poll();assert.equal(toggle.checked,true);
  toggle.checked=false;await toggle.emit('change');await $('save').emit();
  assert.ok(!Object.hasOwn(requests.filter(r=>r.action==='settings').at(-1).args,'longReplyWait'));
  assert.ok(!requests.some(r=>!['settings','status'].includes(r.action)));
});
test('call limits distinguish output inactivity from elapsed duration without guessing why',async()=>{
  const {nav,$,data,poll}=boot();await settle();await nav.voice.emit();
  const exact={dial:112,capture:241,ui:808,duplex:400,signal:981,finish:63188,result:'CALL_LIMIT'};
  Object.assign(data.voice,{state:'LOCAL_KEYWORD',running:true,last_trigger:'KEYWORD'});
  for(const [limit,expected] of [['NO_REPLY_60',/60 秒.*Dot/],['NO_REPLY_180',/3 分钟.*Dot/],['DURATION_900',/15 分钟/],['private',/时限/]]){
    data.voice.attempt={...exact,limit};await poll();
    assert.match($('call-note').textContent,expected);
    assert.doesNotMatch($('call-note').textContent,/你没|你未|无人|private/);
  }
  data.voice.attempt={...exact,result:'ENDED',limit:'NO_REPLY_60'};await poll();
  assert.doesNotMatch($('call-note').textContent,/60 秒/);
});
test('button acknowledgement is opt-out, saved separately and cannot trigger a call',async()=>{
  const {nav,$,requests,data,poll}=boot();await settle();await nav.keys.emit();
  const toggle=$('key-tone');
  assert.ok(ids.includes('key-tone'));
  assert.equal(toggle.checked,true);
  toggle.checked=false;await toggle.emit('change');await $('save').emit();
  assert.equal(requests.filter(x=>x.action==='settings').at(-1).args.muteKeyTone,true);
  data.settings.muteKeyTone=true;await poll();
  assert.equal(toggle.checked,false);
  toggle.checked=true;await toggle.emit('change');await $('save').emit();
  assert.ok(!Object.hasOwn(requests.filter(x=>x.action==='settings').at(-1).args,'muteKeyTone'));
  assert.deepEqual(requests.filter(x=>!['settings','status'].includes(x.action)),[]);
});
test('manual standby keeps the saved phrase but does not imply microphone listening',async()=>{
  const {nav,$,requests,data,poll}=boot();await settle();await nav.keys.emit();
  assert.ok(ids.includes('quiet-standby'));
  assert.equal($('quiet-standby').checked,false);
  $('quiet-standby').checked=true;await $('quiet-standby').emit('change');
  await $('save').emit();
  assert.deepEqual(requests.find(x=>x.action==='settings').args,
    {keyword:'你好星眸',autostart:false,key:'none',quietStandby:true});
  assert.ok(!requests.some(x=>['testWord','setupDot','start'].includes(x.action)));
  data.voice={...data.voice,bound:true,running:true,state:'BUTTON_READY'};
  await poll();await nav.voice.emit();
  assert.match($('listen-state').textContent,/托盘待机/);
  assert.match($('voice-guide').textContent,/托盘/);
  assert.doesNotMatch($('voice-guide').textContent,/说出/);
  assert.match($('phrase').textContent,/不开麦/);
  assert.match($('voice-detail').textContent,/不开麦/);
  await nav.keys.emit();
  assert.ok($('quiet-standby').disabled);
  data.voice.running=false;await poll();
  assert.equal($('quiet-standby').disabled,false);
  $('quiet-standby').checked=false;await $('quiet-standby').emit('change');await $('save').emit();
  assert.equal(requests.filter(x=>x.action==='settings').length,2);
  assert.equal($('phrase').textContent,'你好，星眸');
});
test('manual Dot control opens a local panel, not a call or a change of microphone preference',async()=>{
  const {nav,$,requests,replies,data,poll}=boot();await settle();await nav.voice.emit();
  assert.ok(ids.includes('show-panel'));
  assert.equal($('show-panel').disabled,true);
  data.voice.bound=true;
  await poll();replies.showControl=()=>({opened:true});
  await $('show-panel').emit();
  assert.deepEqual(requests.filter(r=>r.action==='showControl').map(r=>r.args),[{}]);
  assert.match($('notice').textContent,/通话面板/);
  assert.ok(!requests.some(x=>['dial','start','stop','setupDot','settings','testWord'].includes(x.action)));
  Object.assign(data.voice,{running:true,panel_only:true,state:'PANEL_READY',panel_hits:0});
  await poll();
  assert.equal($('stop').hidden,true);
  assert.equal($('start').disabled,true);
  assert.equal($('hangup').disabled,false);
  assert.match($('listen-state').textContent,/等待呼叫/);
  assert.match($('voice-guide').textContent,/面板/);
  data.voice.panel_only=false;data.voice.state='LOCAL_KEYWORD';
  await poll();assert.equal($('stop').hidden,false);assert.equal($('show-panel').disabled,false);
  assert.equal($('hangup').disabled,true);
  for(const stage of ['KEYWORD','DIALING','WAIT_FOR_USER_CALL','MIC_ONLY','LISTENING','SPEAKING']){
    data.voice.state=stage;await poll();assert.equal($('hangup').disabled,false);
  }
  data.voice.state='DOCK_OFFLINE';await poll();assert.equal($('hangup').disabled,true);
  data.voice.state='LOCAL_KEYWORD';
  data.dock.safe=false;await poll();assert.equal($('show-panel').disabled,true);
  data.dock.safe=true;data.dock.online=false;await poll();assert.equal($('show-panel').disabled,true);
  const native=file('../Desk.cs');
  assert.match(native,/action=="showControl"/);
  assert.doesNotMatch(native,/PANEL_CALL|TRAY_CALL|DIALING/);
});
test('three-char nickname uses two syllables in sensitive mode and matches the detector',async()=>{
  const {nav,$,requests}=boot();await settle();await nav.keys.emit();
  const level=$('wake-level'),tip=()=>$('wake-level-tip').textContent;
  level.value='sensitive';await level.emit('change');
  for(const [word,name] of [['大西瓜','西瓜'],['小星星','星星'],['你好小明','小明'],['你好小星星','小星星']]){
    $('keyword').value=word;await $('keyword').emit('input');
    assert.ok(tip().includes('只喊「'+name+'」'),tip());
  }
  for(const word of ['你好明','咪咪','Hey Dot']){
    $('keyword').value=word;await $('keyword').emit('input');
    assert.doesNotMatch(tip(),/只喊/);
  }
  $('keyword').value='大西瓜';await $('keyword').emit('input');
  $('near-word').value='大西北';await $('near-word').emit('input');
  assert.doesNotMatch(tip(),/只喊/);
  assert.ok(!requests.some(r=>['start','settings','testWord'].includes(r.action)));
});
test('sensitive wake is explicit, persists, and compares against regular without arming the station',async()=>{
  const {nav,$,requests,replies,data,poll}=boot();await settle();await nav.keys.emit();
  assert.ok(ids.includes('wake-level'));
  assert.match(file('index.html'),/value="normal" selected>标准/);
  assert.equal($('wake-level').value,'normal');
  $('wake-level').value='sensitive';await $('wake-level').emit('change');
  assert.match($('wake-level-tip').textContent,/星眸/);
  assert.match($('wake-level-tip').textContent,/句中|句子/);
  assert.match($('wake-level-tip').textContent,/误|近音/);
  $('near-word').value='你好星空';await $('near-word').emit('input');
  assert.doesNotMatch($('wake-level-tip').textContent,/只喊|只说/);
  $('near-word').value='';await $('near-word').emit('input');
  replies.testWord=()=>({detected:true,alternate:false});
  await $('test-word').emit();
  assert.deepEqual(requests.find(r=>r.action==='testWord').args,{keyword:'你好星眸',sensitiveWake:true});
  assert.ok(!requests.some(r=>['start','settings'].includes(r.action)));
  assert.match($('word-result').textContent,/标准未识别.*灵敏已识别/);
  await $('save').emit();assert.equal(data.settings.sensitiveWake,true);
  assert.ok(!('strictWake' in data.settings));await poll();
  assert.equal($('wake-level').value,'sensitive');
  $('wake-level').value='strict';await $('wake-level').emit('change');await $('save').emit();
  assert.equal(data.settings.strictWake,true);assert.ok(!('sensitiveWake' in data.settings));
});
test('stricter recognition is optional and repeated endings get a local tip only',async()=>{
  const {requests,replies,$}=boot();await settle();
  assert.equal($('wake-level').value,'normal');
  assert.equal($('repeat-tip').hidden,true);
  $('keyword').value='你好星星';await $('keyword').emit('input');
  assert.equal($('repeat-tip').hidden,false);
  $('keyword').value='你好青禾';await $('keyword').emit('input');
  assert.ok($('repeat-tip').hidden);
  $('near-word').value='你好青松';await $('near-word').emit('input');
  $('wake-level').value='strict';await $('wake-level').emit('change');
  replies.testWord=()=>({detected:false});
  await $('test-word').emit();
  assert.deepEqual(requests.find(x=>x.action==='testWord').args,{keyword:'你好青禾',nearWord:'你好青松',strictWake:true});
  assert.ok(!requests.some(x=>x.action==='settings'||x.action==='start'));
  await $('save').emit();
  assert.equal(requests.find(x=>x.action==='settings').args.strictWake,true);
  $('wake-level').value='normal';await $('wake-level').emit('change');await $('save').emit();
  assert.equal(requests.filter(x=>x.action==='settings').at(-1).args.strictWake,undefined);
});
test('a second phrase stays optional and follows unsaved testing, saving and clearing',async()=>{
  const {requests,replies,$}=boot();await settle();
  assert.ok(ids.includes('near-word'));
  assert.equal($('near-word').value,'');
  $('keyword').value='你好青禾';await $('keyword').emit('input');
  $('near-word').value='你好青禾';await $('near-word').emit('input');
  assert.ok($('test-word').disabled);
  await $('save').emit();
  assert.ok(!requests.some(x=>x.action==='settings'));
  $('near-word').value='你好，青松';await $('near-word').emit('input');
  replies.testWord=()=>({detected:false});
  await $('test-word').emit();
  assert.deepEqual(requests.find(x=>x.action==='testWord').args,{keyword:'你好青禾',nearWord:'你好青松'});
  assert.ok(!requests.some(x=>x.action==='settings' || x.action==='start'));
  await $('save').emit();
  assert.equal(requests.find(x=>x.action==='settings').args.nearWord,'你好青松');
  $('near-word').value='';await $('near-word').emit('input');await $('save').emit();
  assert.equal(requests.filter(x=>x.action==='settings').length,2);
  assert.equal(requests.filter(x=>x.action==='settings').at(-1).args.nearWord,undefined);
});
test('keyword check tests the unsaved word once, without starting the station or calling Dot',async()=>{
  const {nav,$,requests,replies,data,poll}=boot();await settle();await nav.keys.emit();
  assert.ok(ids.includes('test-word') && ids.includes('cancel-word'));
  $('keyword').value='你好，青禾';await $('keyword').emit('input');
  replies.testWord=()=>({detected:true});
  await $('test-word').emit();
  assert.deepEqual(requests.find(x=>x.action==='testWord').args,{keyword:'你好青禾'});
  assert.match($('word-result').textContent,/识别到/);
  assert.ok(!requests.some(x=>['start','settings','setupDot'].includes(x.action)));
  for(const value of ['你好','大西瓜','咪咪']){
    $('keyword').value=value;await $('keyword').emit('input');
    assert.equal($('test-word').disabled,false);
  }
  $('keyword').value='你';await $('keyword').emit('input');
  assert.ok($('test-word').disabled);
  $('keyword').value='你好青禾';await $('keyword').emit('input');
  data.voice.running=true;await poll();assert.ok($('test-word').disabled);
  data.voice.running=false;data.dock.online=false;await poll();assert.ok($('test-word').disabled);
  data.dock.online=true;data.dock.safe=false;await poll();assert.ok($('test-word').disabled);
});
test('a single local test compares both sensitivities without changing the selected mode',async()=>{
  const {nav,$,requests,replies}=boot();await settle();await nav.keys.emit();
  $('keyword').value='你好星星';await $('keyword').emit('input');
  for(const strict of [false,true])for(const detected of [false,true])for(const alternate of [true,false]){
    $('wake-level').value=strict?'strict':'normal';await $('wake-level').emit('change');
    replies.testWord=()=>({detected,alternate});
    await $('test-word').emit();
    const r=$('word-result');
    assert.equal($('wake-level').value,strict?'strict':'normal');
    assert.equal(r.dataset.tone,detected?'ok':'warn');
    assert.ok(r.textContent.includes('标准'+((strict?alternate:detected)?'已识别':'未识别')));
    assert.ok(r.textContent.includes('严格'+((strict?detected:alternate)?'已识别':'未识别')));
    assert.ok(r.textContent.includes('本轮'));
    await $('keyword').emit('input');
    assert.doesNotMatch(r.textContent,/标准已识别|严格已识别/);
  }
  replies.testWord=()=>({detected:true,alternate:'invalid'});
  await $('test-word').emit();
  assert.doesNotMatch($('word-result').textContent,/标准已识别|严格已识别|invalid/);
  assert.ok(!requests.some(x=>['start','dial','settings','setupDot'].includes(x.action)));
  assert.equal(requests.filter(x=>x.action==='testWord').length,9);
});
test('manual keyword test explains a weak repeated ending or a competing phrase without persisting',async()=>{
  const {nav,$,requests,replies}=boot();await settle();await nav.keys.emit();
  $('keyword').value='你好星星';await $('keyword').emit('input');
  $('near-word').value='你好星球';await $('near-word').emit('input');
  for(const [hint,pattern] of [['ENDING',/最后两个字/],['SIMILAR',/易混短语/],['not-a-reason',/没有识别到/]]){
    replies.testWord=()=>({detected:false,hint});
    await $('test-word').emit();
    assert.match($('word-result').textContent,pattern);
    assert.doesNotMatch($('word-result').textContent,/not-a-reason/);
    assert.equal($('word-result').dataset.tone,'warn');
    await $('near-word').emit('input');
    assert.doesNotMatch($('word-result').textContent,pattern);
  }
  replies.testWord=()=>({detected:true,hint:'ENDING'});
  await $('test-word').emit();
  assert.match($('word-result').textContent,/已识别到/);
  assert.doesNotMatch($('word-result').textContent,/最后两个字/);
  assert.equal($('word-result').dataset.tone,'ok');
  assert.ok(!requests.some(x=>['start','dial','settings','setupDot'].includes(x.action)));
});
test('maintenance compares the local desktop files and the handband package separately',async()=>{
  const {replies,nav,$}=boot();await settle();await nav.diag.emit();
  replies.verifyDesktop=()=>({files:42});
  assert.ok(ids.includes('verify-desktop'));
  await $('verify-desktop').emit();assert.match($('desktop-detail').textContent,/42/);
  replies.verifyDesktop=()=>({ok:false,error:'DESKTOP_INTEGRITY'});
  await $('verify-desktop').emit();assert.doesNotMatch($('desktop-detail').textContent,/42/);
  assert.match($('notice').textContent,/校验/);
});
test('local Codex events are opt-in and reversible. Opening the example never installs it',async()=>{
  const {nav,requests,replies,$,poll}=boot();await settle();
  await nav.keys.emit();
  assert.ok(ids.includes('follow-work') && ids.includes('codex-config'));
  assert.equal($('follow-work').checked,false);
  replies.codexConfig=()=>({toml:'[mcp_servers.orbit_desk]\ncommand = "demo"'});
  await $('codex-config').emit();
  assert.match($('recipe-text').value,/mcp_servers/);
  await $('close-recipe').emit();assert.ok(!requests.some(x=>x.action==='settings'));
  $('follow-work').checked=true;await $('follow-work').emit('change');await $('save').emit();await poll();
  assert.equal(requests.filter(x=>x.action==='settings').at(-1).args.workEvents,true);
  $('follow-work').checked=false;await $('follow-work').emit('change');await $('save').emit();
  assert.ok(!requests.filter(x=>x.action==='settings').at(-1).args.workEvents);
});


test('new owners can start with the speaker, without a band, scan, login or dialog from Windows',async()=>{
  const {requests,$,poll,data}=boot();
  data.band.devices=[];data.dock={online:false,safe:false};
  await settle();await poll();requests.length=0;
  assert.match($('hero-title').textContent,/设置你的桌搭/);
  assert.match($('hero-body').textContent,/单独.*Dot|Dot.*单独/);
  assert.doesNotMatch($('hero-body').textContent,/先让 Windows 识别手环/);
  assert.equal($('hero-action').dataset.go,'guide');
  await $('hero-action').emit();
  assert.equal($('setup-guide').open,true);
  assert.deepEqual(requests,[]);
  await $('guide-close').emit();
  data.dock={suffix:'12A5',online:false,safe:false};await poll();
  assert.equal($('hero-action').dataset.section,'audio-settings');
  data.dock.online=true;await poll();
  assert.match($('hero-body').textContent,/默认/);
  data.dock.safe=true;await poll();
  assert.equal($('hero-action').dataset.go,'voice');
  assert.match($('hero-title').textContent,/Dot/);
  assert.equal($('hero-action').dataset.section,undefined);
  await $('hero-action').emit();
  assert.equal($('voice').hidden,false);
  assert.ok(requests.every(x=>x.action==='status'));
});

test('stored band grant only navigates, never verifies it on its own',async()=>{
  const {requests,$,data,poll}=boot();await settle();
  data.band.devices=[{...band,saved:true,paired:true}];await poll();
  assert.equal($('hero-action').dataset.section,'direct-settings');
  assert.doesNotMatch($('hero-title').textContent,/验证成功|已验证/);
  requests.length=0;
  let scrolled=0;
  $('direct-settings').scrollIntoView=()=>{++scrolled;};
  $('notice').hidden=false;$('notice').dataset.tone='warn';$('notice').offsetHeight=84;
  $('install-meter').hidden=true;
  await $('hero-action').emit();
  assert.equal(scrolled,1);
  assert.equal($('notice').hidden,false);
  assert.ok(parseInt($('direct-settings').style.scrollMarginTop,10)>94);
  assert.ok(requests.every(x=>x.action==='status'));
});
test('an unrelated current link cannot authenticate a lone device from the Windows cache',async()=>{
  const {data,$,poll,requests}=boot();await settle();
  data.desktopOnly=true;
  data.band={devices:[band],authenticated:true,installed:true,link:{running:true,route:'direct',state:'ACK',fresh:true,ack:3}};
  await poll();
  assert.equal($('pc-receipt').textContent,'已回应');
  assert.doesNotMatch($('pc-grant').textContent,/已验证/);
  assert.doesNotMatch($('auth-state').textContent,/已验证/);
  assert.equal($('install').disabled,true);
  data.band.devices=[{...band,saved:true}];await poll();
  assert.equal($('pc-grant').textContent,'已保存');
  assert.equal($('pc-pair').textContent,'已直连');
  assert.equal($('pc-receipt').textContent,'已回应');
  assert.equal($('install').disabled,true);
  assert.ok(requests.every(x=>x.action==='status'));
});

test('Windows preflight is explicit and reports mic permission separately from physical availability',async()=>{
  const {requests,$,data,replies,poll}=boot();await settle();
  data.dock={suffix:'1234',online:false,safe:false,mic:'missing',speaker:'missing'};await poll();
  requests.length=0;
  await $('open-guide').emit();
  assert.equal(requests.length,0);
  assert.equal($('guide-radio-check').textContent?.includes('已开启'),false);
  assert.equal($('guide-mic-check').textContent?.includes('已允许'),false);
  assert.match(markup,/只读|不开麦/);
  replies.checkAccess=()=>({radio:'READY',mic:'ALLOWED'});
  await $('guide-check').emit();
  assert.match($('guide-radio-check').textContent,/蓝牙.*已开启/);
  assert.match($('guide-mic-check').textContent,/已允许本地唤醒/);
  assert.doesNotMatch($('guide-mic-check').textContent,/通话成功|麦克风可用/);
  assert.match($('guide-dock-state').textContent,/离线|未就绪/);
  assert.equal($('guide-dot-state').textContent,'待绑定');
  for(const [radio,mic,expected,access] of [
    ['OFF','PROMPT',/已关闭/,/确认/],
    ['DISABLED','DENIED_USER',/受限|禁用/,/未允许/],
    ['MISSING','DENIED_SYSTEM',/未发现|未检测/,/受限|系统/],
    ['NO_CLASSIC','UNKNOWN',/不支持经典/,/未确认/],
    ['other','<weird>',/未确认/,/未确认/],
    ['toString',['ALLOWED'],/未确认/,/未确认/],
  ]){
    replies.checkAccess=()=>({radio,mic});await $('guide-check').emit();
    assert.match($('guide-radio-check').textContent,expected);
    assert.match($('guide-mic-check').textContent,access);
  }
  assert.equal(requests.filter(r=>r.action==='checkAccess').length,7);
  assert.ok(requests.every(r=>r.action==='status'||(r.action==='checkAccess' && !Object.keys(r.args).length)));
  replies.checkAccess=()=>({ok:false,error:'FAILED'});
  await $('guide-check').emit();
  assert.match($('guide-radio-check').textContent,/未确认/);
  replies.checkAccess=()=>({radio:'READY',mic:'ALLOWED'});await $('guide-check').emit();
  replies.settingsSound=()=>({opened:true});
  await $('guide-sound').emit();
  assert.doesNotMatch($('guide-radio-check').textContent,/已开启/);
  assert.doesNotMatch($('guide-mic-check').textContent,/允许/);
});

test('closing and reopening the guide discards a delayed or absent preflight response',async()=>{
  const {requests,$,replies,hostMessage}=boot();await settle();
  replies.checkAccess=()=>({defer:true});
  await $('open-guide').emit();
  await $('guide-check').emit();
  assert.equal($('guide-check').disabled,true);
  const req=requests.find(x=>x.action==='checkAccess');
  await $('guide-close').emit();await $('open-guide').emit();
  hostMessage({id:req.id,ok:true,radio:'READY',mic:'ALLOWED'});await settle();
  assert.equal($('guide-check').disabled,false);
  assert.doesNotMatch($('guide-radio-check').textContent,/已开启/);
  assert.doesNotMatch($('guide-mic-check').textContent,/已允许/);
  await $('guide-close').emit();
  await $('guide-check').emit();
  assert.equal(requests.filter(r=>r.action==='checkAccess').length,1);
});

class Node {
  constructor() {
    this.dataset={};this.style={};this.children=[];this.events={};this.attr={};
    this.classList={toggle(){}};this.textContent='';this.disabled=false;
    this.value='';this.checked=false;
  }
  setAttribute(name,x){this.attr[name]=x;}
  removeAttribute(name){delete this.attr[name];}
  append(...x){this.children.push(...x);}
  replaceChildren(...x){this.children=x;}
  get firstElementChild(){return this.children[0];}
  addEventListener(event,fn){this.events[event]=fn;}
  async emit(event='click'){
    assert.equal(this.disabled,false,'control disabled');
    assert.ok(this.events[event],event);
    this.events[event]();await settle();
  }
  close(){this.open=false;}
  showModal(){this.open=true;}
  focus(){} select(){}
}
function boot(clipboard,clock=Date.now,storage) {
  const elements=Object.fromEntries(ids.map(id=>[id,new Node()]));
  // Match the real initial state of the template's hidden install panel.
  elements['install-meter'].hidden=true;
  const nav=Object.fromEntries(Object.keys({overview:1,devices:1,voice:1,keys:1,faces:1,diag:1})
    .map(p=>{const x=new Node();x.dataset.page=p;return [p,x];}));
  elements['hero-action'].append(new Node());
  const shortcuts=['keys-gesture','gesture-upgrade'].flatMap(id=>{
    const tag=markup.match(new RegExp('<button[^>]*id="'+id+'"[^>]*>'))?.[0];
    if(!tag)return [];
    for(const field of ['go','section'])elements[id].dataset[field]=tag.match(new RegExp('data-'+field+'="([^"]+)"'))?.[1];
    return [elements[id]];
  });
  const document={
    getElementById:id=>{assert.ok(elements[id],'unknown control '+id);return elements[id];},
    createElement:()=>new Node(), createElementNS:()=>new Node(), addEventListener(){},
    querySelectorAll:s=>({'[data-page]':Object.values(nav),'[data-page],[data-go]':[...Object.values(nav),elements['hero-action'],...shortcuts],
      '.pack':elements.packs.children,'#states button':elements.states.children}[s]||[])
  };
  const data={appVersion:'0.1.1',desktopOnly:false,band:{devices:[band]},dock:{online:true,safe:true,suffix:'8352'},
    voice:{running:false,bound:false,state:'OFF',hits:0,duplex:0,output_signal:0},
    settings:{autostart:false,keyword:'你好星眸',key:'none'}};
  const requests=[],timeouts=[],callbacks={},element=id=>elements[id],scheduled=new Map();
  const replies={status:()=>data,scan:()=>data,checkBand:()=>({authenticated:true,installed:false}),
    installBand:()=>({package:'com.local.orbitpet',bundle_version:19,authenticated:true,installed:true,installed_version:19,verification:"version_confirmed"}),openBand:()=>({open_requested:true,screen_verified:false}),
    settings:args=>{data.settings=args;return {settings:args};},
    catalog:()=>({packs:[{id:'a',name:'<b>头戴</b>',builtin:true},{id:'b',name:'小青',builtin:false}],selected:'a'}),
    frames:args=>({frames:{[args.state]:Array(8).fill('data:image/png;base64,AA==')},delays:[]}),
    choose:args=>({selected:args.id}),prompt:()=>({prompt:'画一个机器人'}),
    verifyPackage:()=>({package:'com.local.orbitpet',version:19,size:1872030,sha256:'1'.repeat(64)})};
  const webview={addEventListener:(type,fn)=>{callbacks[type]=fn;},postMessage:msg=>{
    const req=JSON.parse(JSON.stringify(msg));requests.push(req);
    const result=replies[req.action]?.(req.args)||{};
    if(result.defer===true)return;
    queueMicrotask(()=>callbacks.message({data:{id:req.id,ok:true,...result}}));
  }};
  vm.runInNewContext(js,{document,Date:class extends Date{static now(){return clock();}},navigator:{clipboard},window:{chrome:{webview},localStorage:storage,matchMedia:()=>({matches:true})},
    setTimeout:(fn,ms)=>{scheduled.set(fn,ms);return fn;},clearTimeout(fn){scheduled.delete(fn);},setInterval:fn=>timeouts.push(fn),Option:class {}});
  return {document,data,requests,replies,nav,$:element,timer:ms=>[...scheduled.keys()].find(fn=>scheduled.get(fn)===ms),hostMessage:data=>callbacks.message({data}),poll:async()=>{timeouts[0]();await settle();}};
}
test('desk finish persists locally and must not touch a device, change a pack, or restart a call',async()=>{
  const prefs=new Map();
  const storage={getItem:k=>prefs.get(k),setItem:(k,v)=>prefs.set(k,v)};
  const a=boot(undefined,Date.now,storage);await settle();
  assert.equal(a.$('dock-shell').src,'flash-yellow.png');
  assert.equal(a.$('finish-yellow').attr['aria-pressed'],'true');
  await a.$('finish-silver').emit();
  assert.equal(a.$('finish-silver').attr['aria-pressed'],'true');
  assert.equal(a.$('finish-yellow').attr['aria-pressed'],'false');
  assert.equal(a.$('dock-shell').src,'space-silver.png');
  assert.equal(a.$('preview-shell').src,'space-silver.png');
  const b=boot(undefined,Date.now,storage);await settle();
  assert.equal(b.$('dock-shell').src,'space-silver.png');
  assert.equal(b.$('dock-motion').checked,false);
  b.$('dock-motion').checked=true;await b.$('dock-motion').emit('change');
  assert.equal(boot(undefined,Date.now,storage).$('dock-motion').checked,true);
  await b.$('finish-yellow').emit();
  assert.ok([...a.requests,...b.requests].every(r=>r.action==='status'));
  assert.equal(boot(undefined,Date.now,storage).$('dock-shell').src,'flash-yellow.png');
  const blocked={getItem(){throw Error('storage disabled')},setItem(){throw Error('storage disabled')}};
  const c=boot(undefined,Date.now,blocked);await settle();
  await c.$('finish-silver').emit();
  assert.equal(c.$('dock-shell').src,'space-silver.png');
});
test('each selected speaker keeps its own finish through reconnects and page reloads',async()=>{
  const prefs=new Map();
  const storage={getItem:k=>prefs.get(k),setItem:(k,v)=>prefs.set(k,v)};
  const a=boot(undefined,Date.now,storage);await settle();
  await a.$('finish-silver').emit();
  assert.equal(a.$('dock-shell').src,'space-silver.png');
  a.data.dock.suffix='0F74';await a.poll();
  assert.equal(a.$('dock-shell').src,'flash-yellow.png');
  await a.$('finish-yellow').emit();
  a.data.dock.suffix='8352';a.data.dock.online=false;await a.poll();
  assert.equal(a.$('dock-shell').src,'space-silver.png');
  a.data.dock.suffix='../../other';await a.poll();
  assert.equal(a.$('dock-shell').src,'flash-yellow.png');
  assert.deepEqual([...prefs.keys()].sort(),['orbit.ui.finish.0F74','orbit.ui.finish.8352']);
  const b=boot(undefined,Date.now,storage);await settle();
  assert.equal(b.$('dock-shell').src,'space-silver.png');
  assert.ok([...a.requests,...b.requests].every(r=>r.action==='status'));
});
test('overview uses the very same band frames, fresh receipts only, and never a path from an unchecked field',async()=>{
  const {data,$,requests,poll}=boot();await settle();
  assert.equal($('dock-eyes').src,'frames/idle-0.png');
  data.band.link={running:true,fresh:true,route:'direct',state:'ACK',ack:10,last_event:'state',
    reported_face:'waiting',active_pack:'orbit-v8'};
  await poll();
  assert.equal($('dock-eyes').src,'frames/waiting-0.png');
  assert.match($('dock-expression').textContent,/回执.*等待/);
  data.band.link.active_pack='amber-cat';data.band.link.reported_face='done';await poll();
  assert.equal($('dock-eyes').src,'theme1/done-0.png');
  data.band.link.active_pack='tidal-byte';await poll();
  assert.equal($('dock-eyes').src,'theme2/done-0.png');
  data.band.link.fresh=false;await poll();
  assert.equal($('dock-eyes').src,'frames/interrupted-0.png');
  assert.doesNotMatch($('dock-expression').textContent,/回执|已显示/);
  data.band.link.fresh=true;
  for(const field of ['../../wrong','__proto__','constructor','idle-0.png',false,null,{}]){
    data.band.link.active_pack=field;data.band.link.reported_face=field;await poll();
    assert.equal($('dock-eyes').src,'frames/idle-0.png');
  }
  assert.ok(requests.every(x=>x.action==='status'));
});
test('a native call change refreshes status only, coalesces in-flight updates and preserves user input',async()=>{
  const {data,requests,replies,$,hostMessage}=boot();await settle();
  const pulse=()=>hostMessage({event:'voiceChanged',voice:{state:'SPEAKING'},action:'start'});
  const count=()=>requests.filter(x=>x.action==='status').length;
  const initial=count();
  $('keyword').value='你好青禾';await $('keyword').emit('input');
  const expectedWord=$('keyword').value;
  replies.status=()=>({defer:true});
  pulse();pulse();pulse();
  assert.equal(count(),initial+1);
  const req=requests.at(-1);
  assert.equal(req.action,'status');
  assert.doesNotMatch($('hero-title').textContent,/通话中/);
  Object.assign(data.voice,{running:true,web:true,bound:true,fresh:true,state:'DIALING'});
  replies.status=()=>data;
  hostMessage({id:req.id,ok:true,...data,voice:{...data.voice,state:'LOCAL_KEYWORD'}});
  await settle();
  assert.equal(count(),initial+2);
  assert.match($('hero-title').textContent,/联系/);
  assert.equal($('keyword').value,expectedWord);
  assert.ok(requests.every(x=>x.action==='status'));
});

test('no extra call refresh while hidden, editing a prompt, or running a foreground action',async()=>{
  const {document,requests,replies,$,hostMessage}=boot();await settle();
  const pulse=()=>hostMessage({event:'voiceChanged'});
  const count=()=>requests.filter(x=>x.action==='status').length;
  const initial=count();
  document.hidden=true;pulse();await settle();
  document.hidden=false;
  for(const modal of ['recipe','plugin-guide']){
    $(modal).open=true;pulse();await settle();$(modal).open=false;
  }
  assert.equal(count(),initial);
  replies.checkBand=()=>({defer:true});
  const pending=$('check-band').emit();await settle();
  const req=requests.at(-1);
  assert.equal(req.action,'checkBand');
  pulse();pulse();await settle();
  assert.equal(count(),initial);
  hostMessage({id:req.id,ok:true,authenticated:true,installed:true,installed_version:11});
  await pending;await settle();
  assert.equal(count(),initial+1);
  assert.ok(requests.every(x=>['status','checkBand'].includes(x.action)));
});

test('the newest status is fetched after an exclusive action overtakes an old poll',async()=>{
  const {data,replies,requests,$,hostMessage}=boot();await settle();
  const initial=requests.length;
  replies.status=()=>({defer:true});
  hostMessage({event:'voiceChanged'});
  const old=requests.at(-1);
  assert.equal(old.action,'status');
  await $('check-band').emit();await settle();
  replies.status=()=>data;
  hostMessage({id:old.id,ok:true,...data,voice:{bound:true,running:true,web:true,fresh:true,state:'DIALING'}});
  await settle();
  assert.deepEqual(requests.slice(initial).map(x=>x.action),['status','checkBand','status']);
  assert.doesNotMatch($('hero-title').textContent,/联系/);
});

test('manual and automatic band dials keep a watch-side confirmation visible only while needed',async()=>{
  const {data,$,poll,requests,replies,hostMessage,nav}=boot();await settle();data.desktopOnly=true;
  data.band.devices=[{...band,saved:true,connected:true}];await poll();
  assert.ok($('band-confirm').hidden);
  replies.linkBand=()=>({defer:true});
  const run=$('quick-band').emit();await settle();
  const id=requests.find(x=>x.action==='linkBand').id;
  assert.equal($('band-confirm').hidden,false);
  assert.match($('band-confirm-title').textContent,/手环/);
  assert.match($('band-confirm-note').textContent,/同意/);
  assert.match($('band-confirm-note').textContent,/若|如果/);
  hostMessage({id,ok:false,error:'BAND_DIAL_TIMEOUT'});await run;await settle();
  assert.ok($('band-confirm').hidden);
  assert.match($('notice').textContent,/手环.*同意/);
  data.band.link={running:true,state:'STARTING',route:'direct',ack:0};await poll();
  assert.equal($('band-confirm').hidden,false);
  await nav.devices.emit();
  assert.equal($('band-confirm').hidden,false);
  data.band.link={running:true,state:'LINKED',route:'direct',ack:0};await poll();
  assert.match($('band-confirm-title').textContent,/桌宠回执/);
  assert.doesNotMatch($('band-confirm-note').textContent,/同意/);
  data.band.link={running:true,state:'ACK',fresh:true,ack:1,route:'direct'};await poll();
  assert.ok($('band-confirm').hidden);
  data.band.link={running:true,state:'STARTING',route:'phone',ack:0};await poll();
  assert.ok($('band-confirm').hidden);
  data.band.link={running:false,state:'OFF'};data.band.resume={connecting:true,eligible:true};
  await poll();assert.equal($('band-confirm').hidden,false);
  data.band.resume.connecting=false;await poll();assert.ok($('band-confirm').hidden);
});
test('install meter counts only its own outbound fragments and does not claim completion',async()=>{
  const {$,requests,replies,nav,hostMessage}=boot();await settle();
  await nav.devices.emit();await $('check-band').emit();
  replies.installBand=()=>({defer:true});
  const call=$('install').emit();await settle();
  const id=requests.find(r=>r.action==='installBand').id;
  assert.equal($('install-meter').hidden,false);
  assert.equal($('install').disabled,true);
  assert.equal($('install-progress').value,0);
  const feed=(sent,total=2016,other=id)=>hostMessage({id:other,event:'upload',sent,total});
  assert.match($('install-next').textContent,/手环.*同意/);
  feed(0);feed(64);
  assert.doesNotMatch($('install-next').textContent,/同意/);
  assert.equal($('install-progress').value,64);assert.equal($('install-progress').max,2016);
  assert.match($('install-upload').textContent,/64.*2016/);
  for(const [a,b,k] of [[-1],[1],[2017],[0,0],[64.1],[1024,2020],[200,2016,id+1],[2,50000],['<img>']])feed(a,b,k);
  assert.equal($('install-progress').value,64);
  assert.doesNotMatch($('install-next').textContent,/点开/);
  feed(2016);
  assert.match($('install-next').textContent,/应用列表.*点开.*星眸桌宠/);
  assert.match($('install-next').textContent,/手环.*同意/);
  assert.match($('install-upload').textContent,/核对/);
  assert.doesNotMatch($('install-upload').textContent,/已安装|安装成功|已完成/);
  assert.equal($('open-band').disabled,true);
  hostMessage({id,ok:false,error:'INSTALL_UNVERIFIED'});await call;await settle();
  assert.equal($('install-meter').hidden,true);assert.equal($('open-band').disabled,true);
  assert.match($('notice').textContent,/未能确认/);
  feed(0);assert.equal($('install-meter').hidden,true);
  assert.equal(requests.filter(r=>r.action==='installBand').length,1);
});
test('upload messages never settle a non-transfer request or replace consent',async()=>{
  const {$,replies,nav,requests,hostMessage}=boot();await settle();await nav.devices.emit();
  replies.checkBand=()=>({defer:true});const check=$('check-band').emit();await settle();
  const id=requests.find(r=>r.action==='checkBand').id;
  hostMessage({event:'upload',id,sent:64,total:2016,ok:true,authenticated:true,installed:true});
  await settle();
  assert.equal($('install').disabled,true);assert.equal($('open-band').disabled,true);
  hostMessage({id,ok:true,authenticated:true,installed:false});await check;await settle();
  assert.equal($('install').disabled,false);assert.equal($('open-band').disabled,true);
  replies.installBand=()=>({ok:false,error:'CANCELLED'});
  await $('install').emit();
  assert.equal($('install-meter').hidden,true);assert.equal($('install').disabled,false);
});
test('local-only resources, unique DOM ids and complete icon sprite',()=>{
  assert.equal(new Set(ids).size,ids.length);
  for(const m of js.matchAll(/\$\('([^']+)'\)/g)) assert.ok(ids.includes(m[1]),m[1]);
  for(const m of markup.matchAll(/data-icon="([^"]+)"/g))assert.ok(file('icons.svg').includes('id="'+m[1]+'"'));
  for(const m of markup.matchAll(/(?:src|href)="([^"]+)"/g))assert.match(m[1],/^(app\.(js|css)|orbit-128\.png|flash-yellow\.png|frames\/idle-0\.png)$/);
  // Only the two visual preferences may use the local WebView profile.
  const stripped=js.replace(/window\.localStorage\?\.(?:getItem\('orbit\.ui\.'\+key\)|setItem\('orbit\.ui\.'\+key,value\))/g,'');
  assert.doesNotMatch(stripped,/innerHTML|localStorage|sessionStorage|auth_key|document\.cookie|fetch\(|window\.open/);
  assert.deepEqual(Array.from(js.matchAll(/keepChoice\('([^']+)'/g),m=>m[1]),['finish','motion']);
});
test('the six animation sequences match the packaged band artwork frame for frame',()=>{
  const source=file('../watch/src/common/sequence.js');
  const timing=JSON.parse(source.match(/export const delays = (\[[\s\S]*?\n\])/)[1]);
  const preview=JSON.parse(js.match(/const holds=(\[[\s\S]*?\]);/)[1]);
  assert.deepEqual(preview,timing);
  for(const skin of ['frames','theme1','theme2']){
    for(const state of ['idle','thinking','working','waiting','done','interrupted']){
      for(let i=0;i<8;i++){
        const frame=fs.readFileSync(path.join(__dirname,'../watch/src/common',skin,state+'-'+i+'.png'));
        assert.equal(frame.readUInt32BE(16),192);assert.equal(frame.readUInt32BE(20),490);
      }
    }
  }
});
test('themes change the local Codex prompt only and copying requires a real user gesture',async()=>{
  const writes=[];
  const {nav,$,replies,requests}=boot({writeText:async text=>writes.push(text)});await settle();
  const template=file('../faces/PROMPT.md');
  replies.prompt=()=>({prompt:template});
  await nav.faces.emit();await $('prompt').emit();
  assert.equal($('recipe-theme-row').hidden,false);
  assert.equal($('recipe-text').value,template);
  const theme='雾蓝色的小水獭 $& <b>抱着小鱼</b>';
  $('recipe-theme').value=theme;await $('recipe-theme').emit('input');
  assert.ok($('recipe-text').value.includes('【'+theme+'】'));
  assert.equal($('recipe-text').value.replace(theme,'在这里填写角色、配色、性格和喜欢的动作'),template);
  assert.equal(writes.length,0);
  await $('copy-recipe').events.click({isTrusted:false});
  assert.equal(writes.length,0);
  await $('copy-recipe').events.click({isTrusted:true});
  assert.deepEqual(writes,[$('recipe-text').value]);assert.match($('recipe-feedback').textContent,/已复制/);
  $('recipe-theme').value=' ';await $('recipe-theme').emit('input');
  assert.equal($('recipe-text').value,template);
  assert.doesNotMatch($('recipe-feedback').textContent,/已复制/);
  assert.ok(!JSON.stringify(requests).includes(theme));
  await $('close-recipe').emit();
  assert.doesNotMatch(js,/clipboard\.read|execCommand\(|\.writeText\([^)]*recipe-theme/);
});
test('copy fallback selects text, new dialog never carries the previous theme or stale feedback',async()=>{
  let reject;
  const {nav,$,replies}=boot({writeText:()=>new Promise((_,fail)=>{reject=fail;})});await settle();
  replies.prompt=()=>({prompt:file('../faces/PROMPT.md')});
  await nav.faces.emit();await $('prompt').emit();
  $('recipe-theme').value='红色';await $('recipe-theme').emit('input');
  let selected=0;$('recipe-text').select=()=>selected++;
  const result=$('copy-recipe').events.click({isTrusted:true});
  await $('close-recipe').emit();
  replies.codexConfig=()=>({toml:'[mcp_servers.orbit_desk]\ncommand = "launcher"'});
  await nav.keys.emit();await $('codex-config').emit();
  reject(new Error('unavailable'));await result;
  assert.equal(selected,0);
  assert.ok($('recipe-theme-row').hidden);
  assert.equal($('recipe-theme').value,'');
  assert.equal($('recipe-text').value,replies.codexConfig().toml);
  const copy=$('copy-recipe').events.click({isTrusted:true});
  reject(new Error('denied'));await copy;
  assert.equal(selected,1);
  assert.match($('recipe-feedback').textContent,/Ctrl\+C/);
  assert.ok(!$('copy-recipe').disabled);
});
test('discovery, unpaired authorization, installation, open and separate optical confirmation',async()=>{
  const {$,requests,nav}=boot();await settle();
  await nav.devices.emit();await $('scan').emit();
  assert.equal($('check-band').disabled,false);
  assert.equal($('install').disabled,true);
  await $('check-band').emit();await $('install').emit();
  assert.equal($('install').disabled,true);await $('open-band').emit();
  const calls=requests.filter(r=>r.action.endsWith('Band'));
  assert.deepEqual(calls.map(x=>x.action),['checkBand','installBand','openBand']);
  for(const c of calls)assert.deepEqual(c.args,{device_id:band.device_id});
  assert.match($('launch-state').textContent,/无法判断/);
});

test('cached Windows device names never imply that a hand is nearby',async()=>{
  const {$,data,requests,poll,nav}=boot();await settle();await nav.devices.emit();
  for(const id of ['pair-state','band-badge','guide-band-state'])assert.equal($(id).textContent,'系统记录');
  assert.match($('band-detail').textContent,/记录/);
  assert.match($('channel').textContent,/查找手环/);
  assert.doesNotMatch($('channel').textContent,/已发现|可在下一步/);
  assert.ok(!requests.some(x=>x.action==='scan'));
  await $('scan').emit();await settle();
  assert.match($('notice').textContent,/记录/);
  assert.doesNotMatch($('notice').textContent,/已找到/);
  data.band.devices=[{...band,paired:true}];await poll();
  assert.equal($('pair-state').textContent,'已配对');
  assert.match($('channel').textContent,/未确认在线/);
});

test('a scan annotates its own matching row, never elevates a saved setting to a connection',async()=>{
  const {$,replies,data,requests,poll,nav}=boot();await settle();await nav.devices.emit();
  const other={...band,device_id:'fedcfedcfedcfedc'};
  data.band.devices=[band,other];await poll();
  for(const [change,label] of [['new','本轮新增'],['updated','记录已更新'],['changed','系统记录'],[true,'系统记录']]){
    replies.scan=()=>({...data,band:{devices:[{...band,scan_change:change},other]}});
    $('device').value=band.device_id;await $('device').emit('change');
    await $('scan').emit();await poll();
    assert.equal($('pair-state').textContent,label);
    assert.equal($('band-badge').textContent,label);
    assert.doesNotMatch($('channel').textContent,/已确认在线|已发现设备/);
    assert.equal($('install').disabled,true);
    $('device').value=other.device_id;await $('device').emit('change');
    assert.equal($('pair-state').textContent,'系统记录');
    assert.equal($('guide-band-state').textContent,'系统记录');
  }
  assert.ok(requests.every(x=>['status','scan'].includes(x.action)));
});

test('a candidate removed on the next system status is never restored by a past scan',async()=>{
  const {$,replies,data,poll,nav}=boot();await settle();await nav.devices.emit();
  replies.scan=()=>({...data,band:{devices:[{...band,scan_change:'updated'}]}});
  await $('scan').emit();await poll();
  data.band.devices=[];await poll();
  assert.equal($('pair-state').textContent,'未发现');
  assert.ok($('check-band').disabled);
  assert.ok($('band-history').disabled);
  data.band.devices=[band];await poll();
  assert.equal($('pair-state').textContent,'系统记录');
  replies.scan=()=>({...data,band:{error:'RADIO_UNAVAILABLE',devices:[]}});
  await $('scan').emit();
  assert.match($('notice').textContent,/蓝牙/);
  assert.doesNotMatch($('notice').textContent,/暂未找到/);
});

test('a different sole candidate cannot inherit the lost selection',async()=>{
  const {$,data,replies,poll,requests,nav}=boot();await settle();await nav.devices.emit();
  const other={...band,device_id:'aeeff11339966550',saved:true};
  replies.checkBand=()=>({authenticated:true,installed:true,installed_version:8});
  await $('check-band').emit();await poll();
  assert.equal($('open-band').disabled,false);
  data.band.devices=[other];await poll();
  assert.equal($('device').value,'');
  assert.equal($('device').disabled,false);
  assert.match($('band-detail').textContent,/选择/);
  for(const id of ['check-band','install','open-band','upgrade','link-band','forget-band','band-history'])assert.ok($(id).disabled,id);
  await $('device').emit('change');await poll();
  assert.equal($('device').value,'');
  $('device').value=other.device_id;await $('device').emit('change');
  assert.equal($('check-band').disabled,false);
  assert.equal($('open-band').disabled,true);
  data.band.devices=[];await poll();
  data.band.devices=[band];await poll();
  assert.equal($('device').value,'');
  assert.equal($('open-band').disabled,true);
  assert.equal(requests.filter(x=>x.action.endsWith('Band')).length,1);
});
test('scan indicators expire in 90 s, after clock rollback or on radio errors',async()=>{
  for(const mode of ['timer','rollback','radio']){
    let now=480000;
    const {$,data,replies,poll,nav}=boot(null,()=>now);await settle();await nav.devices.emit();
    replies.scan=()=>({...data,band:{devices:[{...band,scan_change:'updated'}]}});
    await $('scan').emit();await poll();
    assert.equal($('pair-state').textContent,'记录已更新');
    if(mode==='timer'){now+=89999;await poll();assert.equal($('pair-state').textContent,'记录已更新');now++;}
    if(mode==='rollback')now--;
    if(mode==='radio'){data.band.error='RADIO_UNAVAILABLE';await poll();delete data.band.error;}
    await poll();
    assert.equal($('pair-state').textContent,'系统记录');
    assert.doesNotMatch($('channel').textContent,/本轮/);
  }
});

test('two bands can be distinguished by the local confirmation label even after a reorder',async()=>{
  const {$,data,poll,nav}=boot();await settle();await nav.devices.emit();
  const alt={...band,device_id:'9abc012301e9fdb4'};
  data.band.devices=[band,alt];await poll();
  let names=JSON.parse($('device').dataset.options);
  assert.equal(names[1][0],band.device_id);
  assert.match(names[1][1],/^345678 ·/);
  assert.match(names[2][1],/^E9FDB4 ·/);
  assert.doesNotMatch(names[2][1],/9abc0123/);
  data.band.devices.reverse();await poll();
  const again=JSON.parse($('device').dataset.options);
  assert.equal(again[1][1],names[2][1]);assert.equal(again[2][1],names[1][1]);
  assert.equal($('device').value,band.device_id);
  assert.match(file('../Desk.cs'),/device\.Substring\(10\)\.ToUpperInvariant\(\)/);
});

test('a system ACL flag never claims a manager owns the channel',async()=>{
  const {$,data,poll}=boot();await settle();
  data.band.devices=[{...band,connected:true,remembered:false}];await poll();
  assert.equal($('pair-state').textContent,'系统已连接');
  assert.match($('channel').textContent,/未确认配对/);
  assert.doesNotMatch($('hero-body').textContent,/其他管理端正在使用/);
  assert.doesNotMatch($('band-detail').textContent,/通道已占用/);
  assert.equal($('install').disabled,true);
  data.band.devices[0].paired=true;await poll();
  assert.match($('channel').textContent,/已配对/);
  assert.doesNotMatch($('channel').textContent,/未确认配对/);
});

test('a missing start is labeled as partial and USB ordering never implies power loss',async()=>{
  const {$,replies,nav}=boot();await settle();await nav.devices.emit();
  const ports={first:'speaker',age_s:403,spread_ms:249,usb_offset_s:135,extra:'private'};
  replies.dockHistory=()=>({result:'partial',limited:false,count:0,episodes:[],ports});
  await $('dock-history').emit();
  assert.match($('dock-history-title').textContent,/缺少.*上线/);
  const words=$('dock-history-rows').children[0].children.map(k=>k.textContent).join('');
  assert.match(words,/扬声器.*249 毫秒[\s\S]*135 秒后/);
  assert.doesNotMatch(words,/private|没电|实际关机|通电时间/);
  ports.spread_ms=2001;await $('dock-history').emit();assert.match($('dock-history-title').textContent,/无法核对/);
});

test('a protected session keeps verified ports and battery but never enables a call',async()=>{
  const {$,data,poll,requests}=boot();await settle();
  Object.assign(data.dock,{online:true,meter_pending:true,safe:false,mic:'ready',speaker:'ready',battery:92,default_output:'elsewhere'});
  Object.assign(data.voice,{running:true,bound:true,web:true,fresh:true,state:'NO_METER'});
  await poll();
  assert.match($('dock-battery').textContent,/92%/);
  assert.match($('check-safe').textContent,/其他设备/);
  for(const id of ['route-detail','voice-guide','dock-detail','hero-body','key-result']){
    assert.match($(id).textContent,/音频.*(核对|确认|检测)|核对.*音频/);
    assert.doesNotMatch($(id).textContent,/离线|关机|长按|切回|默认播放|未连接/);
  }
  assert.doesNotMatch($('dock-badge').textContent,/可用|离线/);
  data.voice.running=false;await poll();
  for(const id of ['start','show-panel','test-word','test-key'])assert.ok($(id).disabled,id);
  assert.doesNotMatch($('voice-detail').textContent,/可开启|点此开启/);
  assert.doesNotMatch($('word-result').textContent,/切回/);
  assert.match($('voice-guide').textContent,/音频/);
  Object.assign(data.dock,{meter_pending:false,safe:true});
  await poll();
  assert.match($('dock-badge').textContent,/可用/);
  assert.equal($('start').disabled,false);
  assert.ok(!requests.filter(x=>['start','openSound','connectDock','testKey','testWord'].includes(x.action)).length);
});

test('unknown endpoint readings are not proof of an offline or powered-down speaker',async()=>{
  const {$,data,poll}=boot();await settle();
  Object.assign(data.dock,{online:false,safe:false,mic:'unknown',speaker:'unknown'});
  Object.assign(data.voice,{running:true,bound:true,web:true,state:'RETRY'});
  await poll();
  for(const id of ['dock-detail','voice-badge','voice-guide','route-detail','hero-body','hero-title']){
    assert.doesNotMatch($(id).textContent,/音频离线|已关机|按电源键|未连接/);
  }
  assert.match($('voice-badge').textContent,/待确认|检测/);
  data.voice.running=false;await poll();
  assert.doesNotMatch($('hero-title').textContent,/离线/);
});

test('display power changes give a routing notice without stopping Dot or the band',async()=>{
  const {$,data,poll,requests}=boot();await settle();
  Object.assign(data.dock,{online:true,safe:true,mic:'ready',speaker:'ready',suffix:'8352'});
  Object.assign(data.voice,{running:true,fresh:true,bound:true,web:true,state:'LOCAL_KEYWORD'});
  for(const [mode,word] of [['dock',/其他媒体/],['unknown',/未确认/],['communications',/通信/],['elsewhere',/其他设备/]]){
    data.dock.default_output=mode;await poll();
    assert.match($('dock-detail').textContent,word);
    assert.doesNotMatch($('route-detail').textContent,/待机已暂停|请先唤醒|已断开/);
    assert.doesNotMatch($('hero-title').textContent,/暂停|断开|恢复|默认/);
    assert.doesNotMatch($('dock-expression').textContent,/中断/);
    assert.match($('dock-badge').textContent,/可用/);
    if(mode==='dock')assert.match($('check-safe').textContent,/桌搭/);
    if(mode==='unknown')assert.match($('check-safe').textContent,/未确认/);
  }
  data.voice.running=false;data.dock.default_output='dock';await poll();
  assert.equal($('start').disabled,false);
  assert.equal(requests.filter(m=>['stop','start','openSound'].includes(m.action)).length,0);
});

test('an active standby that loses the monitor output explains how it will resume',async()=>{
  const {$,data,poll,requests}=boot();await settle();
  Object.assign(data.dock,{online:true,safe:false,mic:'ready',speaker:'ready'});
  Object.assign(data.voice,{running:true,fresh:true,bound:true,web:true,state:'CHECK_DEFAULT_OUTPUT'});
  await poll();
  for(const id of ['hero-body','route-detail']){
    assert.match($(id).textContent,/显示器.*唤醒.*自动恢复/);
    assert.doesNotMatch($(id).textContent,/长按电源键/);
  }
  data.voice.running=false;await poll();
  assert.doesNotMatch($('hero-body').textContent,/自动恢复/);
  data.dock.safe=true;data.voice.running=true;data.voice.state='LOCAL_KEYWORD';await poll();
  assert.doesNotMatch($('hero-body').textContent,/唤醒显示器|自动恢复/);
  assert.equal(requests.filter(m=>['stop','start','openSound'].includes(m.action)).length,0);
});

test('power tip for a completely offline speaker, never when only one endpoint is missing',async()=>{
  const {$,data,poll}=boot();await settle();
  Object.assign(data.dock,{online:false,safe:false,mic:'missing',speaker:'missing'});
  Object.assign(data.voice,{running:true,fresh:true,bound:true,web:true,state:'DOCK_OFFLINE'});
  await poll();
  for(const id of ['dock-detail','hero-body','route-detail'])assert.match($(id).textContent,/关机.*长按电源键约 2 秒.*开机/);
  assert.match($('route-detail').textContent,/回连当前桌搭/);
  for(const a of [{mic:'ready',speaker:'missing'},{mic:'missing',speaker:'ready'},{mic:'ready',speaker:'ready',online:true,safe:true}]){
    Object.assign(data.dock,a);await poll();
    for(const id of ['dock-detail','hero-body','route-detail'])assert.doesNotMatch($(id).textContent,/长按电源键/);
  }
});

test('desk audio history is opt-in, temporary and limited to the elected suffix',async()=>{
  let now=100000;
  const {$,replies,data,poll,requests,nav}=boot(undefined,()=>now);
  await settle();await nav.devices.emit();data.dock.suffix='01AF';await poll();
  assert.equal($('dock-history').disabled,false);
  assert.ok($('dock-history-result').hidden);
  assert.equal(requests.filter(m=>m.action==='dockHistory').length,0);
  const row={age_s:240,spread_ms:302,before_s:3079,first:'speaker',back_ms:null};
  replies.dockHistory=()=>({result:'found',count:2,limited:false,episodes:[row,
    {...row,age_s:3405,spread_ms:260,before_s:1311,back_ms:40392,private:'private'}]});
  await $('dock-history').emit();await poll();
  assert.ok(!$('dock-history-result').hidden);
  assert.match($('dock-history-title').textContent,/2 次/);
  const rows=$('dock-history-rows').children.map(x=>x.children.map(c=>c.textContent).join(' '));
  assert.match(rows[0],/4 分钟前.*扬声器.*302 毫秒[\s\S]*未见恢复/);
  assert.match(rows[1],/56 分钟前.*260 毫秒[\s\S]*40.39 秒/);
  assert.match(rows[0],/此前双向可用 51 分 19 秒/);
  assert.match(rows[1],/此前双向可用 21 分 51 秒/);
  assert.doesNotMatch(rows.join(),/已关机|关了电源|private/);
  assert.deepEqual(requests.filter(m=>m.action==='dockHistory').map(m=>m.args),[{suffix:'01AF'}]);
  assert.equal(requests.filter(m=>m.action==='reconnect').length,0);
  now+=61000;await poll();
  assert.ok($('dock-history-result').hidden);
  assert.equal($('dock-history-rows').children.length,0);
  for(const [value,match] of [
    [{result:'none',count:0,episodes:[],limited:false},/未找到/],
    [{result:'unavailable',count:0,episodes:[],limited:true},/无法核对/],
    [{result:'found',count:1,episodes:[row],limited:true},/至少 1 次/],
    [{result:'found',count:1,episodes:[{...row,first:'private'}],limited:false},/无法核对/],
    [{result:'found',count:1,episodes:[{...row,back_ms:-2}],limited:false},/无法核对/],
    [{result:'found',count:1,episodes:[{...row,age_s:86401}],limited:false},/无法核对/],
    [{result:'found',count:1,episodes:[{...row,before_s:'private'}],limited:false},/无法核对/],
    [{result:'found',count:1,episodes:[{...row,before_s:1}],limited:false},/无法核对/],
    [{result:'found',count:1,episodes:[{...row,before_s:86400}],limited:false},/无法核对/],
    [{result:'found',count:1,episodes:[{...row,spread_ms:2030}],limited:false},/无法核对/]
  ]){
    replies.dockHistory=()=>({...value,private:'raw'});
    await $('dock-history').emit();await poll();
    assert.match($('dock-history-title').textContent,match);
    assert.doesNotMatch($('dock-history-title').textContent,/private|raw/);
  }
  data.dock.suffix='33AA';await poll();assert.ok($('dock-history-result').hidden);
  data.dock.suffix=null;await poll();assert.ok($('dock-history').disabled);
  assert.match(file('../Desk.cs'),/action=="dockHistory"[^\n]*!ActivePairWindow\(\)/);
});

test('a selected-band diagnostic is explicit, local and uses a closed vocabulary',async()=>{
  const {$,replies,data,poll,requests,nav}=boot();await settle();await nav.devices.emit();
  let reveals=0;
  $('band-history-result').scrollIntoView=opts=>{assert.equal(opts.block,'nearest');reveals++;};
  data.band.devices=[{...band,connected:true}];await poll();
  assert.ok(!$('band-history').disabled);
  assert.ok($('band-history-result').hidden);
  assert.equal(requests.filter(r=>r.action==='bandHistory').length,0);
  requests.length=0;
  for(const [result,match] of [
    [{result:'recent',failures:11,age_s:8,limited:false},/11 次.*8 秒.*验证失败|验证失败.*11 次.*8 秒/],
    [{result:'recent',failures:3,age_s:120,limited:true},/至少 3 次/],
    [{result:'none',failures:0,age_s:null,limited:false},/未发现.*不能/],
    [{result:'recent',failures:1,age_s:901,limited:false},/无法核对/],
    [{result:'recent',failures:0,age_s:2,limited:false},/无法核对/],
    [{result:'recent',failures:65,age_s:2,limited:false},/无法核对/],
    [{result:'none',failures:0,age_s:null,limited:true},/无法核对/],
    [{result:'secret',failures:0,age_s:null,limited:false},/无法核对/]
  ]){
    replies.bandHistory=()=>({...result,private:'raw-address'});
    await $('band-history').emit();await poll();
    assert.ok(!$('band-history-result').hidden);
    assert.match($('band-history-result').textContent,match);
    assert.doesNotMatch($('band-history-result').textContent,/secret|raw-address/);
    assert.equal($('install').disabled,true);
  }
  assert.deepEqual(requests.filter(r=>r.action!=='status').map(r=>[r.action,r.args]),
    Array.from({length:8},()=>['bandHistory',{device_id:band.device_id}]));
  assert.equal(reveals,8);
  const native=file('../Desk.cs');
  assert.match(native,/action=="bandHistory"[^\n]*!ActivePairWindow\(\)/);
});

test('Bluetooth observations clear on selection changes, scan, link, or no band',async()=>{
  const {$,replies,requests,data,poll}=boot();await settle();
  replies.bandHistory=()=>({result:'recent',failures:4,age_s:24,limited:false});
  await $('band-history').emit();
  assert.match($('band-history-result').textContent,/4 次/);
  await $('scan').emit();assert.ok($('band-history-result').hidden);
  await $('band-history').emit();
  data.band.devices=[band,{...band,device_id:'2222333344445555'}];await poll();
  $('device').value='2222333344445555';await $('device').emit('change');
  assert.ok($('band-history-result').hidden);
  await $('band-history').emit();
  data.band.link={route:'direct',state:'ACK',fresh:true,running:true};await poll();
  assert.ok($('band-history').disabled);
  assert.ok($('band-history-result').hidden);
  assert.equal($('band-history-result').textContent,'');
  assert.equal(requests.filter(x=>x.action==='bandHistory').length,3);
  const other=boot();await settle();other.data.band.devices=[];await other.poll();
  assert.ok(other.$('band-history').disabled);
  assert.ok(other.$('history-controls').hidden);
});

test('a device error never enables installation or exposes untrusted diagnostic details',async()=>{
  const {data,replies,$,poll}=boot();await settle();
  data.band.devices=[{...band,connected:true}];await poll();
  assert.match($('channel').textContent,/系统.*连接/);
  assert.equal($('band-badge').textContent,'系统已连接');
  assert.doesNotMatch($('hero-label').textContent,/等待配对/);
  assert.equal($('check-band').disabled,true);
  data.band.devices=[{...band,connected:false}];await poll();
  replies.checkBand=()=>({ok:false,error:'internal-device-address-123'});
  await $('check-band').emit();
  assert.doesNotMatch($('notice').textContent,/internal-device/);
  assert.equal($('install').disabled,true);
});
test('home explains the offline dock even with a band in another manager and links only to audio',async()=>{
  const {data,$,requests,poll}=boot();await settle();
  data.band.devices=[{...band,connected:true}];
  Object.assign(data.voice,{bound:true,running:true,web:false,state:'DOCK_OFFLINE',fresh:true});
  Object.assign(data.dock,{online:false,safe:false,mic:'missing',speaker:'missing'});
  await poll();
  assert.match($('hero-title').textContent,/桌搭.*离线/);
  assert.match($('hero-body').textContent,/8352.*开机/);
  assert.match($('voice-detail').textContent,/暂时无法唤醒/);
  assert.equal($('hero-signal').dataset.tone,'warn');
  assert.equal($('hero-action').dataset.section,'audio-settings');
  let scrolled=false;$('audio-settings').scrollIntoView=()=>{scrolled=true;};
  await $('hero-action').emit();
  assert.equal($('page-title').textContent,'设备连接');
  assert.equal(scrolled,true);
  assert.equal(requests.filter(m=>m.action!=='status').length,0);
  Object.assign(data.dock,{online:true,safe:true,mic:'ready',speaker:'ready'});
  Object.assign(data.voice,{state:'LOCAL_KEYWORD',web:true});
  data.settings.keyword='你好星眸';
  await poll();
  assert.match($('hero-title').textContent,/可以唤醒/);
  assert.match($('hero-body').textContent,/你好，星眸/);
  assert.equal($('hero-signal').dataset.tone,'ok');
  assert.equal($('hero-action').dataset.go,'voice');
  assert.ok(!$('hero-action').dataset.section);
  assert.match($('band-badge').textContent,/系统已连接/);
});

test('a live process with a stale report never invites speech or a button press',async()=>{
  const {data,$,requests,poll}=boot();await settle();
  Object.assign(data.voice,{bound:true,running:true,state:'LOCAL_KEYWORD',web:true,fresh:false,
    key_status:'READY',key_action:'call'});
  data.settings.key='call';
  for(const state of ['LOCAL_KEYWORD','LISTENING','SPEAKING','BUTTON_READY']){
    data.voice.state=state;await poll();
    assert.match($('hero-title').textContent,/状态.*更新/);
    for(const id of ['voice-badge','listen-state','hero-signal']){
      assert.notEqual($(id).dataset.tone,'ok');
    }
    assert.doesNotMatch($('key-activity').textContent,/可接收|短按可/);
    assert.match($('voice-guide').textContent,/等待.*更新/);
    assert.doesNotMatch($('voice-guide').textContent,/说出唤醒词/);
    assert.equal($('stop').disabled,false);
  }
  data.voice.state='LOCAL_KEYWORD';
  Object.assign(data.voice,{fresh:true,web:false});
  await poll();
  assert.notEqual($('hero-signal').dataset.tone,'ok');
  assert.notEqual($('voice-badge').dataset.tone,'ok');
  assert.doesNotMatch($('hero-title').textContent,/可以唤醒/);
  assert.equal(requests.filter(m=>m.action!=='status').length,0);
});

test('duplex audio alone is not confirmation of an active Dot call',async()=>{
  const {data,$,poll}=boot();await settle();
  const current={dial:5,capture:80,ui:195,duplex:275};
  Object.assign(data.voice,{bound:true,running:true,web:true,fresh:true,last_trigger:'KEYWORD',call_ui_and_audio:true});
  for(const state of ['LISTENING','SPEAKING']){
    data.voice.state=state;
    for(const attempt of [null,{}, {duplex:40,signal:50},{ui:55},{...current,ui:-1},
        {...current,ui:'0'},{...current,finish:390},{...current,result:'ENDED'}]){
      data.voice.attempt=attempt;
      await poll();
      assert.match($('hero-title').textContent,/确认通话/);
      assert.notEqual($('hero-signal').dataset.tone,'ok');
      for(const id of ['listen-state','check-voice','voice-badge','hero-label']){
        assert.doesNotMatch($(id).textContent,/通话中|正在说话/);
      }
    }
    data.voice.attempt=current;
    await poll();
    assert.equal($('hero-title').textContent,'Dot 通话中');
    assert.doesNotMatch($('listen-state').textContent,/正在说话/);
    data.voice.fresh=false;await poll();
    assert.match($('check-evidence').textContent,/上次/);
    assert.doesNotMatch($('call-outcome').textContent,/进行中/);
    data.voice.fresh=true;
  }
  data.voice.state='LOCAL_KEYWORD';data.settings.keyword='你好星眸';
  await poll();
  assert.match($('hero-body').textContent,/通话中/);
  assert.doesNotMatch($('hero-body').textContent,/听到应答/);
});

test('previous response delay is bounded and independent of device brightness and the name of a face',async()=>{
  const {data,$,poll}=boot();await settle();
  const link={running:true,route:'direct',state:'ACK',ack:9,frames:299,light:'held',fresh:true};
  data.band.link=link;
  const baseline={count:5,recent_ms:435,max_ms:1235};
  for(const value of [null,{}, {...baseline,count:0},{...baseline,max_ms:300},{...baseline,recent_ms:'3'},
        {...baseline,count:1.5},{...baseline,max_ms:8001}]){
    link.responses=value;await poll();
    assert.equal($('check-responses').textContent,'—');
  }
  link.responses={...baseline,face:'SECRET'};await poll();
  assert.match($('check-responses').textContent,/5 次.*435 毫秒.*1235 毫秒/);
  assert.doesNotMatch($('check-responses').textContent,/SECRET|已点亮/);
  Object.assign(link,{running:false,state:'OFF',end:'exit'});await poll();
  assert.match($('check-responses').textContent,/435 毫秒/);
  assert.equal($('link-light').textContent,'未确认');
  link.ack=0;await poll();
  assert.equal($('check-responses').textContent,'—');
});

test('an interruption keeps recent totals without reporting current brightness or inviting new sends',async()=>{
  const {data,$,poll,requests}=boot();await settle();
  const link={running:true,route:'direct',state:'ACK',ack:9,frames:299,light:'held',
    fresh:true,advancing:true,frame_run_sec:140,longest_run_sec:140};
  data.band.link=link;
  Object.assign(data.voice,{bound:true,running:true,web:true,fresh:true,state:'LOCAL_KEYWORD'});
  for(const [event,title] of [['hide',/隐藏|后台/],['exit',/退出/],['gap',/间断|中断/]]){
    link.last_event=event;
    await poll();
    for(const id of ['link-state','guide-band-state','band-badge','hero-title','link-motion']){
      assert.match($(id).textContent,title,id);
      assert.notEqual($(id).dataset.tone,'ok');
    }
    assert.equal($('link-ack').textContent,'9');
    assert.equal($('link-frames').textContent,'299');
    assert.equal($('link-light').textContent,'未确认');
    assert.doesNotMatch($('check-span').textContent,/本段/);
    assert.ok($('send-states').children.every(x=>x.disabled));
    assert.equal($('hero-action').dataset.go,'devices');
    assert.equal($('hero-signal').dataset.tone,'warn');
    assert.doesNotMatch($('voice-guide').textContent,/桌宠|手环/);
    assert.doesNotMatch($('link-guide').textContent,/正在尝试重新打开/);
  }
  Object.assign(link,{state:'RECOVERING',last_event:'hide'});await poll();
  assert.match($('hero-title').textContent,/恢复/);
  assert.match($('link-guide').textContent,/尝试重新打开/);
  data.voice.state='DIALING';await poll();
  assert.match($('hero-title').textContent,/联系/);
  assert.match($('link-state').textContent,/恢复/);
  Object.assign(link,{state:'ACK',last_event:'beat',ack:10,frames:345});
  data.voice.state='LOCAL_KEYWORD';await poll();
  assert.equal($('link-light').textContent,'成功');
  assert.match($('hero-title').textContent,/可以唤醒/);
  assert.ok($('send-states').children.every(x=>!x.disabled));
  assert.equal(requests.filter(m=>m.action!=='status').length,0);
});

test('home prioritizes the running Dot session without claiming a human answer',async()=>{
  const {data,$,requests,poll}=boot();await settle();
  Object.assign(data.band,{link:{running:true,state:'ACK',ack:3,fresh:true}});
  Object.assign(data.voice,{bound:true,running:true,web:true,fresh:true,attempt:{dial:10,capture:65,ui:124,duplex:235}});
  for(const [state,label] of [['KEYWORD',/联系/],['DIALING',/联系/],['MIC_ONLY',/等待/],
        ['LISTENING',/通话中/],['SPEAKING',/通话中/],['RELEASING',/结束/]]){
    data.voice.state=state;await poll();
    assert.match($('hero-title').textContent,label);
    assert.equal($('hero-action').dataset.go,'voice');
    assert.doesNotMatch($('hero-body').textContent,/已回答|已回复|说出唤醒词/);
    assert.doesNotMatch($('voice-guide').textContent,/说出唤醒词/);
  }
  data.voice.state='LOCAL_KEYWORD';
  data.dock.safe=false;await poll();
  assert.match($('hero-body').textContent,/默认/);
  assert.notEqual($('listen-state').dataset.tone,'ok');
  assert.notEqual($('voice-badge').dataset.tone,'ok');
  assert.equal($('hero-action').dataset.section,'audio-settings');
  assert.equal(requests.filter(m=>m.action!=='status').length,0);
});

test('manual standby distinguishes the face key and the call key; a session timeout is actionable',async()=>{
  const {data,$,poll}=boot();await settle();
  data.settings.quietStandby=true;data.settings.key='face';
  Object.assign(data.voice,{bound:true,running:true,web:true,fresh:true,state:'BUTTON_READY',
    key_status:'READY',key_action:'face'});
  await poll();
  assert.match($('hero-body').textContent,/托盘/);
  assert.doesNotMatch($('hero-body').textContent,/短按|唤醒词/);
  assert.match($('listen-state').textContent,/托盘/);
  data.settings.key='toggle';data.voice.key_action='call';
  await poll();assert.match($('hero-body').textContent,/短按.*麦克风键/);
  data.voice.key_status='WAIT_MEDIA';
  await poll();assert.match($('hero-body').textContent,/托盘/);
  assert.doesNotMatch($('hero-body').textContent,/短按/);
  data.voice.state='LOGIN_REQUIRED';
  await poll();assert.match($('hero-body').textContent,/重新登录/);
  assert.equal($('hero-signal').dataset.tone,'warn');
  assert.doesNotMatch($('hero-body').textContent,/短按/);
});

test('saved Dot binding, active login and dock availability are distinct',async()=>{
  const {data,$,poll}=boot();await settle();
  data.voice={...data.voice,bound:true,running:true,state:'DOCK_OFFLINE'};data.dock.online=false;
  await poll();assert.equal($('profile-state').textContent,'已绑定');
  assert.match($('voice-guide').textContent,/回连/);assert.equal($('reconnect').disabled,false);
  data.voice.state='LOGIN_REQUIRED';data.dock.online=true;await poll();
  assert.match($('voice-guide').textContent,/重新登录/);assert.equal($('reconnect').disabled,true);
  assert.equal($('unbind').disabled,true);
  data.voice.running=false;await poll();
  assert.equal($('unbind').disabled,false);
  data.voice.bound=false;await poll();assert.equal($('unbind').hidden,true);
});
test('safe audio and user binding gate wake, setting changes survive status updates',async()=>{
  const {data,$,poll,requests}=boot();await settle();
  assert.equal($('start').disabled,true);
  data.voice.bound=true;data.dock.safe=false;await poll();
  assert.equal($('start').disabled,true);
  data.dock.safe=true;await poll();
  await $('start').emit();
  $('keyword').value='小咪你好';await $('keyword').emit('change');await poll();
  assert.equal($('keyword').value,'小咪你好');
  await $('save').emit();
  assert.equal(requests.find(r=>r.action==='settings').args.keyword,'小咪你好');
  assert.equal($('save').disabled,true);
});
function withLibrary(app) {
  const {data,replies}=app;
  data.selected_pack='orbit-v8';
  replies.catalog=()=>({selected:data.selected_pack,packs:[
    {id:'orbit-v8',name:'星眸',builtin:true},{id:'amber-cat',name:'橘灯猫',builtin:true},
    {id:'tidal-byte',name:'潮汐像素',builtin:true},{id:'local-pet',name:'小青',builtin:false}
  ]});
  replies.choose=({id})=>({selected:data.selected_pack=id});
  return app;
}
test('manual selection preempts an active rotation, including the same pack, but cannot change an upload',async()=>{
  const {nav,$,data,replies,requests,poll}=withLibrary(boot());await settle();
  const link=data.band.link={running:true,fresh:true,route:'direct',state:'ACK',ack:12,version:17,
    reported_face:'working',active_pack:'orbit-v8',sweep:{stage:'active',count:2,target:3}};
  await poll();await nav.faces.emit();
  assert.match($('pack-tip').textContent,/点选.*停止轮测/);
  assert.ok([...$('packs').children].every(b=>!b.disabled));
  await $('packs').children[0].emit();await settle();
  await $('packs').children[1].emit();await settle();
  assert.deepEqual(requests.filter(r=>r.action==='choose').map(r=>r.args.id),['orbit-v8','amber-cat']);
  assert.ok(!requests.some(r=>r.action==='testFaces'));
  replies.cancelFaces=()=>({queued:true});
  await $('packs').children[3].emit();await settle();
  assert.ok(requests.some(r=>r.action==='cancelFaces'));
  assert.ok(!requests.some(r=>r.action==='syncPack'));
  link.sync='syncing';await poll();assert.ok([...$('packs').children].every(b=>b.disabled));
});

test('busy on a competing link clears on the same device receipt, other errors persist',async()=>{
  for(const code of ['BUSY','AUTH_FAILED']){
    const {data,$,replies,poll,requests,timer}=boot();await settle();
    data.desktopOnly=true;data.band.devices=[{...band,saved:true}];
    data.band.resume={eligible:true,enabled:true,paused:false};
    await poll();
    replies.linkBand=()=>({ok:false,error:code});
    await $('quick-band').emit();await settle();
    assert.equal(requests.filter(x=>x.action==='linkBand').length,1);
    assert.equal($('notice').hidden,false);
    if(code==='BUSY')assert.ok(timer(4800),'BUSY must be transient');
    data.band.devices[0].live_session=true;
    data.band.link={route:'direct',state:'ACK',running:true,fresh:true,version:19,ack:2,reported_face:'idle'};
    await poll();
    assert.equal($('notice').hidden,code==='BUSY');
    assert.equal(requests.filter(x=>x.action==='linkBand').length,1);
  }
});
test('a busy status read preserves the last known view and never erases real errors',async()=>{
  const {data,$,replies,poll}=boot();await settle();
  data.band.link={route:'direct',state:'ACK',running:true,fresh:true,version:19,ack:2,reported_face:'idle'};
  await poll();
  const previous=$('band-pet-version').textContent;
  $('notice').hidden=true; // matches initial hidden attribute in the real document
  replies.status=()=>({ok:false,error:'BUSY'});
  await poll();assert.equal($('band-pet-version').textContent,previous);
  assert.ok($('notice').hidden);
  replies.status=()=>data;await poll();assert.ok($('notice').hidden);
});
test('waiting for an upgrade receipt leaves no permanent banner or replayed write',async()=>{
  for(const code of ['UPDATE_RECEIPT_TIMEOUT','UPDATE_TARGET_CHANGED']){
    const {data,$,replies,poll,requests,timer}=boot();await settle();
    data.desktopOnly=true;data.band.devices=[{...band,saved:true}];await poll();
    replies.updateBand=()=>({ok:false,error:code});
    await $('quick-upgrade').emit();await settle();
    assert.match($('notice').textContent,/未开始/);
    assert.ok(timer(4800));
    assert.ok($('open-pet').hidden);
    assert.equal(requests.filter(r=>r.action==='updateBand').length,1);
  }
});
test('the handband preference comes from its direct worker, never from a previous selection',async()=>{
  const {data,$,requests,poll}=boot();await settle();
  const view=data.band.link={running:true,state:'ACK',route:'direct',version:19,ack:8,fresh:true,
    reported_face:'idle',sense_requested:true,sense:'listening',motion_level:2};
  await poll();
  assert.match($('gesture-hint').textContent,/这只手环.*记住|记住.*这只手环/);
  assert.doesNotMatch($('gesture-hint').textContent,/仅本次/);
  assert.ok($('gesture-control').checked);
  assert.equal($('motion-level').value,'2');
  view.running=false;await poll();assert.ok(!$('gesture-control').checked);
  Object.assign(view,{running:true,sense_requested:false,sense:'off'});await poll();
  assert.ok(!$('gesture-control').checked);
  Object.assign(view,{sense_requested:true,sense:'listening'});await poll();
  assert.ok($('gesture-control').checked);
  assert.equal(requests.filter(r=>r.action==='setMotion').length,0);
});
test('after a verified upgrade a legacy wire 10 callback is not release 0.1.9',async()=>{
  const {data,$,replies,poll}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,saved:true}];await poll();
  replies.updateBand=()=>({package:'com.local.orbitpet',installed:true,authenticated:true,bundle_version:19,
    installed_version:19,verification:'version_confirmed',link_pending:true});
  await $('quick-upgrade').emit();await settle();
  assert.ok(!$('open-pet').hidden);
  Object.assign(data.band.devices[0],{live_session:true,live_update:true});
  data.band.link={route:'direct',state:'ACK',running:true,fresh:true,version:10,ack:2,reported_face:'idle'};
  await poll();
  for(const id of ['home-pet-version','band-pet-version','pc-installed']){
    assert.match($(id).textContent,/已安装 V1\.0\.2/);
    assert.doesNotMatch($(id).textContent,/0\.1\.9|运行中/);
  }
  assert.ok($('open-pet').hidden && $('update-hint').hidden && $('quick-upgrade').hidden);
  assert.match($('version-note').textContent,/版本.*待确认/);
  data.band.link.version=19;
  await poll();assert.match($('home-pet-version').textContent,/运行中 V1\.0\.2/);
});
test('installation prompts outlive the notice until the target band returns the verified build',async()=>{
  for(const entry of ['install','quick-upgrade','resume','opening','listed']){
    const {nav,$,data,replies,requests,poll}=boot();await settle();
    data.desktopOnly=true;data.band.devices=[{...band,saved:true}];await poll();
    const first=entry==='install'||entry==='listed';
    const result={package:'com.local.orbitpet',bundle_version:19,authenticated:true,installed:true,
       installed_version:19,verification:'version_confirmed'};
    if(entry==='listed')Object.assign(result,{installed_version:null,verification:'listed_after_transfer'});
    if(entry==='resume')result.link_pending=true;
    if(entry==='opening')result.link={route:'direct',running:true,state:'LINKED'};
    replies.installBand=replies.updateBand=()=>result;
    if(first)await $('check-band').emit();
    await $(first?'install':'quick-upgrade').emit();await settle();
    assert.equal($('open-pet').hidden,false,entry);
    assert.match($('open-pet-title').textContent,/手环.*打开.*星眸桌宠/);
    assert.match($('open-pet-help').textContent,/应用列表/);
    await nav.overview.emit();await poll();
    assert.equal($('open-pet').hidden,false);
    if(entry==='listed')assert.doesNotMatch($('open-pet-help').textContent,/已确认 V1/);
    const ack={state:'ACK',running:true,route:'direct',fresh:true,version:19,ack:3,reported_face:'idle'};
    data.band.link=ack;await poll();assert.equal($('open-pet').hidden,false,'unknown target');
    data.band.devices[0].live_session=true;
    for(const patch of [{route:'phone'},{state:'SENT'},{version:13},{fresh:false},{last_event:'exit'},{ack:0}]){
      data.band.link={...ack,...patch};await poll();assert.equal($('open-pet').hidden,false,JSON.stringify(patch));
    }
    data.band.link=ack;await poll();
    assert.equal($('open-pet').hidden,true);
    assert.match($('install-state').textContent,/V1/);
    assert.match($('auth-state').textContent,/已验证/);
    data.band.link={state:'OFF',running:false};await poll();
    assert.ok($('open-pet').hidden);
    assert.ok(!requests.some(r=>r.action==='linkBand'));
  }
});
test('reminder can be dismissed and cancellation never looks like a completed update',async()=>{
  const {data,$,replies,poll}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,saved:true}];await poll();
  replies.updateBand=()=>({ok:false,error:'CANCELLED'});await $('quick-upgrade').emit();
  assert.ok($('open-pet').hidden);
  replies.updateBand=()=>({package:'com.local.orbitpet',bundle_version:19,installed:true,authenticated:true,
    installed_version:19,verification:'version_confirmed',link_pending:true});
  await $('quick-upgrade').emit();await settle();assert.equal($('open-pet').hidden,false);
  await $('open-pet-dismiss').emit();await poll();assert.ok($('open-pet').hidden);
});
test('choosing a built-in pack once persists it and waits for a matching live skin receipt',async()=>{
  const {nav,$,data,requests,poll}=withLibrary(boot());await settle();
  const link=data.band.link={running:true,fresh:true,route:'direct',state:'ACK',ack:10,version:13,
    reported_face:'working',active_pack:'orbit-v8'};
  await poll();await nav.faces.emit();
  await $('packs').children[1].emit();
  assert.deepEqual(requests.filter(r=>r.action==='choose').map(r=>r.args),[{id:'amber-cat'}]);
  assert.match($('pack-receipt').textContent,/等待.*橘灯猫/);
  assert.doesNotMatch($('pack-receipt').textContent,/已确认.*橘灯猫/);
  link.active_pack='amber-cat';link.ack++;await poll();
  assert.match($('pack-receipt').textContent,/手环已确认.*橘灯猫/);
  await nav.overview.emit();assert.equal($('dock-eyes').src,'theme1/working-0.png');
  await nav.faces.emit();
  for(const field of [{fresh:false},{fresh:true,last_event:'hide'},{last_event:'gap'},{running:false}]){
    Object.assign(link,field);await poll();
    assert.doesNotMatch($('pack-receipt').textContent,/手环已确认/);
  }
  assert.ok(!requests.some(r=>['updateBand','unlinkBand','sendFace','syncPack'].includes(r.action)));
});
test('a changed selection from another client can be switched back with one click without disturbing a custom preview',async()=>{
  const {nav,$,data,requests,poll}=withLibrary(boot());await settle();
  data.band.link={running:true,fresh:true,route:'direct',state:'ACK',ack:10,version:13,
    reported_face:'idle',active_pack:'orbit-v8'};
  await poll();await nav.faces.emit();
  data.selected_pack=data.band.link.active_pack='tidal-byte';data.band.link.ack++;await poll();
  assert.match($('pack-receipt').textContent,/手环已确认.*潮汐像素/);
  assert.equal($('packs').children[2].attr['aria-pressed'],'true');
  assert.equal(requests.some(x=>x.action==='choose'),false);
  await $('packs').children[0].emit();
  assert.equal(requests.filter(x=>x.action==='choose').at(-1).args.id,'orbit-v8');
  await $('packs').children[3].emit();
  data.selected_pack=data.band.link.active_pack='amber-cat';data.band.link.ack++;await poll();
  assert.equal($('packs').children[3].attr['aria-pressed'],'true');
  assert.match($('pack-receipt').textContent,/手环已确认.*橘灯猫/);
  assert.equal(requests.filter(x=>x.action==='choose').length,1);
});
test('v8 never fabricates a pack receipt, gives an upgrade path and actually changes desktop preview',async()=>{
  const {nav,$,data,requests,poll}=withLibrary(boot());await settle();
  data.band.link={running:true,fresh:true,route:'direct',state:'ACK',ack:9,version:8,
    reported_face:'thinking',active_pack:'orbit-v8'};
  await poll();await nav.faces.emit();
  assert.match($('pack-receipt').textContent,/一套表情.*升级/);
  assert.doesNotMatch($('pack-receipt').textContent,/手环(最近回报|已确认)/);
  assert.equal($('pack-upgrade').hidden,false);
  await $('packs').children[2].emit();await nav.overview.emit();
  assert.equal($('dock-eyes').src,'theme2/thinking-0.png');
  assert.match($('dock-expression').textContent,/电脑预览/);
  assert.ok(!requests.some(r=>['updateBand','unlinkBand','syncPack'].includes(r.action)));
});
test('local preview respects saved pack without a link, and custom selection still requires a separate action',async()=>{
  const {nav,$,data,requests,poll}=withLibrary(boot());await settle();
  data.selected_pack='amber-cat';await poll();
  assert.equal($('dock-eyes').src,'theme1/idle-0.png');
  await nav.faces.emit();await $('packs').children[3].emit();
  assert.ok(!requests.some(r=>['choose','syncPack'].includes(r.action)));
  await $('choose').emit();await nav.overview.emit();
  assert.equal($('dock-eyes').src,'data:image/png;base64,AA==');
  assert.match($('dock-model').attr['aria-label'],/预览/);
  assert.ok(!requests.some(r=>r.action==='syncPack'));
});
test('local animated previews, prompt, file verification and host data sanitization',async()=>{
  const {nav,$,requests,replies}=boot();await settle();
  await nav.faces.emit();assert.equal($('packs').children.length,2);
  assert.equal($('frame').src,'data:image/png;base64,AA==');
  await $('states').children[2].emit();
  assert.equal(requests.filter(r=>r.action==='frames').at(-1).args.state,'working');
  await $('packs').children[1].emit();await $('choose').emit();
  assert.equal($('choose').disabled,true);
  await $('prompt').emit();assert.equal($('recipe-text').value,'画一个机器人');await $('close-recipe').emit();
  replies.frames=()=>({frames:{idle:Array(8).fill('https://not-local.example/test')}});
  await $('states').children[0].emit();assert.equal($('frame').hidden,true);
  await nav.diag.emit();await $('verify').emit();assert.match($('digest').textContent,/SHA-256/);
});
test('a saved device offers a single upgrade control and displays confirmed versions',async()=>{
  {
    const control='quick-upgrade';
    const {data,$,replies,requests,poll}=boot();await settle();
    data.desktopOnly=true;data.band.devices=[{...band,saved:true}];
    data.band.link={running:false,state:'OFF',route:'direct',ack:9,version:8,version_at:1700000000};
    await poll();
    for(const id of ['home-pet-version','band-pet-version'])assert.match($(id).textContent,/上次.*0\.1\.7/);
    for(const id of ['home-build','band-build'])assert.match($(id).textContent,/0\.1\.1/);
    assert.equal($(control).disabled,false);
    data.band.devices[0].connected=true;
    data.band.link={running:true,route:'direct',state:'ACK',ack:4,fresh:true,version:8};
    await poll();assert.equal($(control).disabled,true);
    data.band.devices[0].live_update=true;
    await poll();assert.equal($(control).disabled,false);
    assert.ok($('advanced-update').hidden && $('upgrade').disabled);
    assert.match($('band-pet-version').textContent,/0\.1\.7/);
    assert.doesNotMatch($('band-pet-version').textContent,/上次|V1/);
    assert.match($('upgrade-guide').textContent,/自动暂停/);
    assert.equal(requests.filter(x=>x.action!=='status').length,0);
    replies.updateBand=()=>({ok:false,error:'LINK_TIMEOUT'});
    await $(control).emit();
    assert.deepEqual(requests.filter(x=>x.action!=='status').map(x=>x.action),['updateBand']);
    assert.equal(requests.filter(x=>x.action==='updateBand')[0].args.pause_current,true);
    assert.match($('notice').textContent,/手环.*超时/);
    assert.doesNotMatch($('notice').textContent,/文件/);
    for(const patch of [{route:'phone'},{fresh:false},{version:19},{version:20},{sweep:{stage:'active'}}]){
      const old=data.band.link;data.band.link={...old,...patch};await poll();
      assert.equal($(control).disabled,true,JSON.stringify(patch));data.band.link=old;
    }
  }
});
test('a saved device can request a signed upgrade in one step, never on a receipt alone',async()=>{
  const {data,$,replies,requests,poll}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,saved:true}];await poll();
  assert.equal($('quick-upgrade').hidden,false);
  for(const state of [{saved:false},{connected:true},{pending:true}]){
    data.band.devices=[{...band,saved:true,...state}];await poll();
    assert.ok($('quick-upgrade').disabled && $('quick-upgrade').hidden);
  }
  data.band.devices=[{...band,saved:true}];
  data.band.link={running:true,route:'direct',state:'ACK',ack:3,version:8,fresh:true};await poll();
  assert.ok($('quick-upgrade').disabled);
  assert.match($('upgrade-guide').textContent,/结束联动/);
  data.band.link={running:false,state:'OFF'};await poll();
  assert.ok(requests.every(x=>x.action==='status'));
  replies.updateBand=()=>({authenticated:true,installed:true,package:'com.local.orbitpet',bundle_version:19,
    installed_version:19,verification:'version_confirmed',link:{route:'direct',running:true,state:'LINKED'}});
  await $('quick-upgrade').emit();
  assert.deepEqual(requests.filter(x=>x.action!=='status').map(({action,args})=>[action,args]),[['updateBand',{device_id:band.device_id}]]);
  assert.ok($('notice').hidden);
  assert.match($('open-pet-help').textContent,/已确认 V1/);
  assert.ok($('quick-upgrade').hidden);
});
test('only verified older applications may be upgraded and the new version must be read back',async()=>{
  const {replies,$,requests}=boot();await settle();
  assert.equal($('upgrade').disabled,true);
  replies.checkBand=()=>({authenticated:true,installed:true,installed_version:null});
  await $('check-band').emit();assert.equal($('upgrade').disabled,true);
  for(const v of [19,20,21]){
    replies.checkBand=()=>({authenticated:true,installed:true,installed_version:v});
    await $('check-band').emit();assert.equal($('upgrade').disabled,true);
  }
  replies.checkBand=()=>({authenticated:true,installed:true,installed_version:11});
  replies.updateBand=()=>({package:'com.local.orbitpet',bundle_version:19,authenticated:true,installed:true,installed_version:19,verification:'version_confirmed'});
  await $('check-band').emit();await $('upgrade').emit();
  assert.equal($('upgrade').disabled,true);
  assert.match($('upgrade-guide').textContent,/V1/);
  assert.deepEqual(requests.find(r=>r.action==='updateBand').args,{device_id:band.device_id});
  assert.ok($('notice').hidden);
  assert.match($('open-pet-help').textContent,/已确认 V1/);
});
test('confirmation of a new install requires authentication and matching version or a listing after transfer',async()=>{
  const {replies,$}=boot();await settle();
  const valid={package:'com.local.orbitpet',bundle_version:19,installed:true,authenticated:true,installed_version:19,verification:'version_confirmed'};
  for(const answer of [{...valid,package:'other'},{...valid,bundle_version:11},{...valid,authenticated:false},{...valid,installed_version:11},
      {...valid,installed:false},{...valid,installed_version:null},{...valid,verification:'listed_after_transfer'}]){
    replies.installBand=()=>answer;
    await $('check-band').emit();await $('install').emit();
    assert.equal($('open-band').disabled,true);
    assert.equal($('install').disabled,true);
  }
  replies.installBand=()=>({package:'com.local.orbitpet',bundle_version:19,authenticated:true,installed:true,installed_version:null,verification:'listed_after_transfer'});
  await $('check-band').emit();await $('install').emit();
  assert.ok($('notice').hidden);
  assert.match($('open-pet-help').textContent,/列表.*版本/);
  assert.equal($('open-band').disabled,false);
});
test('legacy custom image users keep the cache capability after the V1 upgrade',async()=>{
  const {replies,$}=boot();await settle();
  for(const v of [10,12]){
    replies.checkBand=()=>({authenticated:true,installed:true,installed_version:v});
    await $('check-band').emit();
    assert.equal($('upgrade').disabled,false);
    assert.ok(!ids.includes('upgrade-preview'));
    assert.match($('upgrade-guide').textContent,/自定义/);
    assert.ok($('upgrade-guide').textContent.includes(v===10?'0.1.9':'0.2.1'));
  }
  replies.checkBand=()=>({authenticated:true,installed:true,installed_version:9});
  await $('check-band').emit();
  assert.equal($('upgrade').disabled,false);
});
test('work changes and received traffic are separate and malformed counters stay hidden',async()=>{
  const {data,$,poll}=boot();await settle();
  const link=data.band.link={state:'ACK',ack:4000,running:true,version:8,light:'held',fresh:true,
    route:'direct',hides:1,traffic:{states:17,beats:13,missing:1,first:5},
    hide_traffic:{states:2057,beats:693,missing:0,first:4},work_changes:{raw:19,shown:4}};
  await poll();
  assert.match($('check-traffic').textContent,/17.*13.*缺 1/);
  assert.match($('check-last-traffic').textContent,/2057.*693/);
  assert.match($('check-work-changes').textContent,/19.*4/);
  for(const bad of [false,'12',-1,1.5,NaN,Number.MAX_SAFE_INTEGER+1]){
    link.traffic.missing=bad;link.hide_traffic.beats=bad;link.work_changes.raw=bad;
    await poll();
    for(const x of ['check-traffic','check-last-traffic','check-work-changes'])assert.equal($(x).textContent,'—');
  }
});
test('short foreground waits are separate from failed lamp and missing callbacks',async()=>{
  const {data,$,poll}=boot();await settle();
  const link=data.band.link={state:'ACK',ack:7,running:true,version:8,light:'held',fresh:true,
    route:'direct',hides:0,missed_callbacks:0,failed_hides:0,refresh_waits:{count:1,settle_ms:24,next_ms:3414}};
  await poll();
  assert.match($('check-waits').textContent,/1 次.*24 毫秒.*3414 毫秒/);
  assert.equal($('check-missed').textContent,'0 次');
  assert.equal($('check-hide-fail').textContent,'0 次');
  for(const bad of [null,{}, {count:false,settle_ms:6,next_ms:9},{count:0,settle_ms:6,next_ms:9},
                   {count:1,settle_ms:2500,next_ms:9},{count:1,settle_ms:10,next_ms:20000}]){
     link.refresh_waits=bad;await poll();
     assert.equal($('check-waits').textContent,'—');
  }
});
test('lamp failure shortly before a hide is a count and time and never a claim of cause',async()=>{
  const {data,$,poll}=boot();await settle();
  const link=data.band.link={state:'ACK',ack:5,running:true,version:8,light:'held',fresh:true,
    route:'direct',hides:3,failed_hides:1,failed_hide_ms:15};
  await poll();
  assert.match($('check-hide-fail').textContent,/1 次.*15 毫秒/);
  link.failed_hide_ms=null; await poll();
  assert.equal($('check-hide-fail').textContent,'1 次');
  link.failed_hide_ms=1001;link.failed_hides=4;await poll();
  assert.equal($('check-hide-fail').textContent,'—');
});
test('reported level is bounded, may be zero and never confirms the screen is illuminated',async()=>{
  const {data,$,poll}=boot();await settle();
  const link=data.band.link={state:'ACK',ack:3,running:true,version:11,light:'held',fresh:true,
    route:'direct',display_level:0,display_age:2,display_before_hide:{value:88,seconds:0}};
  await poll();
  assert.match($('check-level').textContent,/0.*255/);
  assert.match($('check-hide-level').textContent,/88.*255/);
  assert.doesNotMatch($('check-level').textContent,/亮屏|已亮/);
  link.display_age=46;link.display_before_hide={value:256,seconds:2};await poll();
  assert.equal($('check-level').textContent,'—');
  assert.equal($('check-hide-level').textContent,'—');
  link.display_age=0;link.display_level=253;link.running=false;await poll();
  assert.equal($('check-level').textContent,'—');
});
test('V1 preserves customized packs and is the only desktop upgrade destination',async()=>{
  const {replies,$,nav,requests}=boot();await settle();await nav.devices.emit();
  assert.ok(!ids.includes('upgrade-preview') && !ids.includes('verify-preview'));
  for(const from of [8,9,10,11,12,13,14,15,16,17,18]){
    replies.checkBand=()=>({installed:true,authenticated:true,installed_version:from});
    await $('check-band').emit();
    assert.ok($('quick-upgrade').hidden && !$('advanced-update').hidden);
    assert.equal($('upgrade').disabled,false,'from v'+from);
    replies.updateBand=()=>({package:'com.local.orbitpet',bundle_version:19,installed:true,authenticated:true,
      installed_version:from,verification:'version_confirmed'});
    await $('upgrade').emit();
    assert.doesNotMatch($('notice').textContent,/已确认升级到/);
    assert.ok($('link-band').disabled);
  }
  assert.ok(!requests.some(r=>r.action==='previewBand'));
});
test('call expressions follow this Dot call and never attribute a local fault to a band receipt',async()=>{
  const {data,poll,$}=boot();await settle();
  data.dock={suffix:'8352',online:true,safe:true};
  data.band.link={state:'OFF',running:false};
  const v=data.voice={...data.voice,web:true,bound:true,fresh:true,running:true};
  const ready={duplex:220,ui:145,signal:530};
  for(const [state,attempt,expected] of [['LOCAL_KEYWORD',{},'idle'],['DIALING',{},'waiting'],
    ['MIC_ONLY',{ui:12},'waiting'],['LISTENING',{duplex:45},'waiting'],['LISTENING',ready,'thinking'],
    ['SPEAKING',{ui:145,duplex:220},'thinking'],['SPEAKING',ready,'working'],['LISTENING',ready,'thinking'],
    ['MEDIA_LOST',{},'interrupted'],['LOCAL_KEYWORD',{},'idle']]){
    Object.assign(v,{state,attempt});await poll();
    assert.equal($('dock-eyes').src,'frames/'+expected+'-0.png',state);
  }
  v.expression='done';await poll();assert.equal($('dock-eyes').src,'frames/done-0.png');
  delete v.expression;
  data.band.link={running:true,state:'ACK',ack:10,fresh:true,version:17,route:'direct',
    active_pack:'orbit-v8',reported_face:'idle'};
  data.dock.online=false;await poll();
  assert.equal($('dock-eyes').src,'frames/interrupted-0.png');
  assert.doesNotMatch($('dock-expression').textContent,/回执/);
  data.dock.online=true;data.band.link={running:false,state:'ERROR'};
  await poll();assert.equal($('dock-eyes').src,'frames/interrupted-0.png');
});
test('five added slots stay distinct from custom slot 3 and the older band preview',async()=>{
  const {data,poll,nav,replies,requests,$}=withLibrary(boot());await settle();
  const extra=[["sprout-glow","萤芽",4,"theme3"],["neon-fault","霓虹故障",5,"theme4"],["code-rain","数字雨",6,"theme5"],["luma-pupil","星糖大眼",7,"theme6"],["prompt-cursor","终端光标",8,"theme7"]];
  replies.catalog=()=>({selected:data.selected_pack,packs:extra.map(([id,name])=>({id,name,builtin:true}))});
  const link=data.band.link={running:true,state:'ACK',route:'direct',ack:2,fresh:true,version:13,active_pack:'orbit-v8',reported_face:'idle'};
  await poll();await nav.faces.emit();
  await $('packs').children[0].emit();await settle();
  assert.match($('pack-receipt').textContent,/萤芽.*升级/);
  for(const [i,[id,title,slot,dir]] of extra.entries()){
    link.version=16;link.active_pack=id;link.ack++;
    await $('packs').children[i].emit();await settle();await poll();
    assert.match($('pack-receipt').textContent,new RegExp('确认.*'+title));
    assert.equal($('packs').children[i].children[0].children[0].src,dir+'/idle-0.png');
    assert.ok($('pack-sync').hidden);
  }
  assert.ok(!requests.some(r=>['syncPack','testFaces','previewBand'].includes(r.action)));
});
test('custom sync requires supported v10, exact imported digest and fresh animation receipt',async()=>{
  const {nav,data,requests,replies,poll,$}=boot();await settle();
  const digest='3'.repeat(64);
  const link=data.band.link={state:'ACK',ack:3,running:true,version:9,skin:0,light:'held',fresh:true,route:'direct'};
  replies.catalog=()=>({packs:[{id:'built-in',builtin:true},{id:'custom',builtin:false,sha256:digest,watch_ready:true}],selected:'built-in'});
  await nav.faces.emit();
  assert.ok(ids.includes('send-pack') && ids.includes('pack-sync-text'));
  await $('packs').children[1].emit();
  assert.equal($('send-pack').disabled,true);
  link.version=10;link.assets=false;await poll();assert.equal($('send-pack').disabled,true);
  link.assets=true;await poll();assert.equal($('send-pack').disabled,false);
  link.version=11;await poll();assert.equal($('send-pack').disabled,true);
  for(const v of [12,13,14,15,16]){
    link.version=v;await poll();assert.equal($('send-pack').disabled,v===13);
  }
  replies.syncPack=()=>{link.sync='syncing';link.completed=12;link.cached=8;return {queued:true};};
  await $('send-pack').emit();
  assert.deepEqual(requests.find(r=>r.action==='syncPack').args,{id:'custom',sha256:digest});
  assert.equal($('send-pack').disabled,true);
  assert.match($('pack-sync-text').textContent,/12.*48/);
  assert.match($('pack-sync-text').textContent,/复用 8/);
  link.cached=18;await poll();
  assert.doesNotMatch($('pack-sync-text').textContent,/复用 18/);
  link.cached=12;
  assert.equal($('cancel-pack').hidden,false);
  link.sync='confirming';await poll();
  assert.doesNotMatch($('pack-sync-text').textContent,/已切换/);
  link.sync='applied';link.completed=48;link.active_pack='custom';await poll();
  assert.doesNotMatch($('pack-sync-text').textContent,/已切换|已回报这套/);
  link.custom_sha256='2'.repeat(64);await poll();
  assert.match($('pack-sync-text').textContent,/其他自定义/);
  const receipt=$('packs').children[1].children.at(-1);
  assert.ok(receipt.hidden);
  link.custom_sha256=digest;await poll();
  assert.equal(receipt.hidden,false);
  assert.equal(receipt.textContent,'手环');
  assert.match($('pack-sync-text').textContent,/已回报这套自定义/);
  assert.match($('pack-sync-text').textContent,/复用 12/);
  for(const delta of [{fresh:false},{last_event:'hide'},{last_event:'gap'},{light:'failed'},{state:'RECOVERING'}]){
    const original={...link};Object.assign(link,delta);await poll();
    assert.doesNotMatch($('pack-sync-text').textContent,/已切换|已回报这套/);
    assert.ok(receipt.hidden);
    assert.match($('pack-sync-text').textContent,/新回执|未确认/);
    for(const name of Object.keys(delta))link[name]=original[name];
  }
  link.cached=48;await poll();
  assert.match($('pack-sync-text').textContent,/复用 48/);
  link.sync='failed';link.sync_error='display';await poll();
  assert.match($('pack-sync-text').textContent,/显示失败/);
  assert.doesNotMatch($('pack-sync-text').textContent,/已切换/);
  link.sync_error='verify';link.completed=0;
  for(const v of [10,12,14,15,16,17,18,19]){
    link.version=v;await poll();
    assert.match($('pack-sync-text').textContent,/校验失败/);
    assert.doesNotMatch($('pack-sync-text').textContent,/有符号字节|v16/);
    assert.equal($('pack-sync-text').textContent.includes('升级桌宠'),v<15);
  }
  link.version=14;link.completed=19;await poll();
  assert.doesNotMatch($('pack-sync-text').textContent,/v15/);
  assert.equal(requests.some(r=>r.action==='previewBand'),false);
});
test('large imported artwork stays local and cannot be sent',async()=>{
  const {nav,data,requests,replies,$}=boot();await settle();
  data.band.link={state:'ACK',ack:2,running:true,version:10,assets:true,skin:0,light:'held',fresh:true,route:'direct'};
  replies.catalog=()=>({packs:[{id:'large',builtin:false,watch_ready:false,sha256:'a'.repeat(64)}],selected:'large'});
  await nav.faces.emit();assert.ok($('send-pack').disabled);
  assert.match($('pack-sync-text').textContent,/28 KiB/);
  assert.equal(requests.some(r=>r.action==='syncPack'),false);
  assert.equal($('frame').hidden,false);
});
test('reading back the old v8 never confirms a V1 upgrade', async()=>{
  const {replies,$}=boot();await settle();
  replies.checkBand=replies.updateBand=()=>({authenticated:true,installed:true,installed_version:8});
  await $('check-band').emit();await $('upgrade').emit();
  assert.doesNotMatch($('notice').textContent,/已确认升级/);
  assert.equal($('upgrade').disabled,true);
  assert.equal($('link-band').disabled,true);
});
test('saved authorization is a native-only hint and does not imply this session is authenticated', async()=>{
  const {data,$,poll,requests,replies}=boot();await settle();
  data.band.devices=[{...band,saved:true}];await poll();
  assert.match($('auth-state').textContent,/已保存/);
  assert.equal($('install').disabled,true);
  assert.equal($('forget-band').hidden,false);
  replies.forgetBand=()=>{data.band.devices=[band];return {forgotten:true};};
  await $('forget-band').emit();
  assert.deepEqual(requests.find(r=>r.action==='forgetBand').args,{device_id:band.device_id});
  assert.equal($('forget-band').hidden,true);
});
test('device grant retrieval requires native consent and a verified check or a confirmed direct launch',()=>{
  const native=file('../Desk.cs');
  const before=native.indexOf('DeviceConsent(action,');
  const read=native.indexOf('Vault.Read(device)');
  const save=native.indexOf('Vault.SaveAfterCheck(');
  assert.ok(before>0 && read>before,'Confirm the selected device before decryption');
  assert.ok(save>read && save>native.indexOf('if(!Ok(result))return result;'));
  assert.match(native,/action=="checkBand" && remember/);
  assert.match(native,/action=="linkBand" && remember && BandVault.DirectStart\(result\)/);
  assert.match(native,/result\["desktopOnly"\]=!PhoneKit.Included/);
  assert.match(native,/action=="listPhones".*action=="linkPhone".*!PhoneKit.Included/);
  assert.match(native,/true.Equals\(result\["authenticated"\]\)/);
  assert.match(native,/Vault\.Forget\(device\)/);
  assert.doesNotMatch(native,/args\["(remember|useSaved|saved)"\]/);
});
test('saved Dot can be checked with a disconnected dock without starting audio or requesting a call',async()=>{
  const {data,$,nav,poll,requests,replies}=boot();await settle();await nav.voice.emit();
  assert.ok($('inspect-dot').disabled);
  data.dock.online=false;data.voice={state:'DOCK_OFFLINE',bound:true,running:true};
  await poll();
  assert.equal($('inspect-dot').disabled,false);
  assert.match($('binding').textContent,/已保存|已绑定/);
  requests.length=0;
  for(const [check,pattern] of [['verified',/昵称.*通话入口.*未拨号/],['login',/登录/],['mismatch',/昵称/],
      ['missing',/通话入口/],['uncertain',/无法确认/],['permission',/权限/],['busy',/窗口/],['certificate',/证书.*代理/],['site.example',/未完成/]]){
    replies.inspectDot=()=>({check,path:'private'});
    await $('inspect-dot').emit();
    assert.match($('inspect-result').textContent,pattern);
    assert.doesNotMatch($('inspect-result').textContent,/site\.example|private/);
  }
  assert.deepEqual(requests.filter(x=>x.action!=='status').map(x=>[x.action,x.args]),
    Array.from({length:9},()=>['inspectDot',{}]));
  data.voice.state='SPEAKING';await poll();assert.equal($('inspect-dot').disabled,true);
  data.voice.bound=false;await poll();assert.equal($('inspect-zone').hidden,true);
  assert.doesNotMatch($('inspect-result').textContent,/未完成/);
});
test('recent interruptions expose relative timing, not a dial action or a claim of panel uptime',async()=>{
  const {data,$,poll,nav,requests}=boot();await settle();await nav.diag.emit();
  assert.equal($('incident-history').hidden,true);
  const link=data.band.link={route:'phone',running:false,ack:6900,frames:71265,state:'OFF',
    missed_callbacks:1,incidents:[
    {kind:'timeout',offset_ms:180,phase_ms:2000,new_frames_ms:3001},
    {kind:'gap',offset_ms:18717562,phase_ms:23334592,gap_ms:6201},
    {kind:'hide',offset_ms:43249547,phase_ms:11047925,failed_ms:15,new_frames_ms:188906,code:-220,request_ms:15120},
    {kind:'exit',offset_ms:44811224,phase_ms:233242,request_ms:15510,new_frames_ms:16677},
    {kind:'sensitive',offset_ms:44811224,phase_ms:100,code:384},
    {kind:'hide',offset_ms:-6,phase_ms:500,code:'private.app'},
  ]};
  requests.length=0;
  await poll();
  assert.equal($('incident-history').hidden,false);
  assert.match($('incident-count').textContent,/上次.*4/);
  assert.match($('check-missed').textContent,/1 次/);
  const list=$('incidents').children;
  assert.equal(list.length,4);
  const desc=item=>[item.textContent,...item.children.map(desc)].join(' ');
  const exit=desc(list[0]),hide=desc(list[1]);
  assert.match(exit,/主动退出/);assert.doesNotMatch(exit,/已恢复|重开|新帧/);
  assert.match(hide,/页面隐藏/);
  assert.match(hide,/3 分 9 秒/);
  assert.match(hide,/15 毫秒/);
  assert.match(hide,/错误码 -220/);
  assert.match(hide,/请求重开/);
  assert.match(desc(list[2]),/间断.*未确认/);
  assert.match(desc(list[3]),/回调超时.*新帧/);
  assert.doesNotMatch(desc($('incidents')),/亮屏正常|黑屏时长|sensitive|private/);
  assert.ok(requests.every(r=>r.action==='status'));
  link.incidents=[];await poll();
  assert.equal($('incident-history').hidden,true);
  assert.equal($('incidents').children.length,0);
});
test('diagnostic counts new frames per face and yields to calls and image transfer',async()=>{
  const {data,$,poll,nav,requests,replies}=boot();await settle();await nav.devices.emit();
  const link=data.band.link={state:'ACK',ack:4,running:true,fresh:true,route:'direct',light:'held',version:11};
  await poll();
  for(const disabled of [{fresh:false},{light:'failed'},{sync:'syncing'},{sync:'confirming'},{last_event:'hide'},{route:null}]) {
    const previous={...link};
    Object.assign(link,disabled);await poll();
    assert.equal($('test-faces').disabled,true);
    for(const k of Object.keys(disabled))link[k]=previous[k];
  }
  data.voice={running:true,state:'SPEAKING'};await poll();assert.equal($('test-faces').disabled,true);
  data.voice.state='LOCAL_KEYWORD';await poll();
  for(const route of ['direct','phone']){
    link.route=route;
    replies.testFaces=()=>{link.sweep={stage:'active',count:2,target:3,max_ms:154};return {queued:true};};
    replies.cancelFaces=()=>{link.sweep={stage:'stopped',count:2,max_ms:154,reason:'cancel'};return {queued:true};};
    await $('test-faces').emit();
    assert.equal($('test-faces').disabled,true);assert.equal($('cancel-faces').hidden,false);
    assert.ok($('send-states').children.every(x=>x.disabled));
    assert.deepEqual($('send-states').children.map(x=>x.dataset.current),['','', '', 'active','','']);
    assert.match($('sweep-note').textContent,/2\s*\/\s*6.*等待/);
    await $('cancel-faces').emit();
    assert.equal($('cancel-faces').hidden,true);
    assert.match($('sweep-note').textContent,/停止/);
    assert.ok($('send-states').children.every(x=>x.dataset.current===''));
    link.sweep={stage:'failed',count:2,max_ms:154,reason:'timeout'};await poll();
    assert.match($('check-sweep').textContent,/2\s*\/\s*6.*超时/);
    link.sweep={stage:'passed',count:6,max_ms:153};await poll();
    assert.match($('sweep-note').textContent,/6\s*\/\s*6.*153.*毫秒/);
    assert.doesNotMatch($('check-sweep').textContent,/已亮|亮屏正常|已显示/);
    assert.equal($('test-faces').disabled,false);
  }
  assert.ok(requests.filter(r=>['testFaces','cancelFaces'].includes(r.action)).every(r=>!Object.keys(r.args).length));
  assert.equal(requests.filter(r=>['testFaces','cancelFaces'].includes(r.action)).length,4);
  assert.ok(!requests.some(r=>['sendFace','openBand','linkBand','linkPhone'].includes(r.action)));
});
test('independent control, six requested states, new acknowledgements and recovery do not imply a lit display',async()=>{
  const {replies,$,data,requests,poll}=boot();await settle();
  const link={running:true,state:'SENT',ack:0,frames:0,light:null};
  replies.checkBand=()=>({authenticated:true,installed:true,installed_version:11});
  replies.linkBand=()=>{data.band.link=link;return {link};};
  replies.unlinkBand=()=>{link.running=false;link.state='OFF';return {requested:true};};
  replies.sendFace=()=>({queued:true,screen_verified:false});
  assert.equal($('link-band').disabled,true);
  await $('check-band').emit();await $('link-band').emit();
  assert.equal($('link-light').textContent,'未确认');assert.equal($('link-frames').textContent,'—');
  assert.equal($('check-band').disabled,true);assert.equal($('scan').disabled,true);
  for(const btn of $('send-states').children)await btn.emit();
  assert.deepEqual(requests.filter(x=>x.action==='sendFace').map(x=>x.args.state),['idle','thinking','working','waiting','done','interrupted']);
  assert.equal($('link-state').textContent,'已发出指令');
  Object.assign(link,{state:'ACK',ack:3,frames:28,light:'held',fresh:true});await poll();
  assert.equal($('link-frames').textContent,'28');assert.equal($('link-light').textContent,'成功');
  link.state='RECOVERING';await poll();
  assert.equal($('link-light').textContent,'未确认');assert.ok($('send-states').children.every(x=>x.disabled));
  await $('unlink-band').emit();
  assert.equal($('link-data').hidden,true);
  assert.equal($('check-band').disabled,false);
  assert.deepEqual(requests.find(x=>x.action==='linkBand').args,{device_id:band.device_id});
  assert.deepEqual(requests.find(x=>x.action==='unlinkBand').args,{});
});
test('power readings say when they were sampled and cannot imply a lit display',async()=>{
  const {data,poll,$}=boot();await settle();
  assert.ok(ids.includes('check-power') && ids.includes('check-hide-power'));
  const l=data.band.link={route:'direct',running:true,state:'ACK',ack:2,frames:84,light:'held',
    fresh:false,advancing:false,observed_sec:68,receipt_age:27,hides:1,
    power:{charge:'charging',percent:100},power_age:42,before_hide:{charge:'unplugged',percent:91,seconds:5}};
  await poll();
  assert.match($('check-power').textContent,/100%.*充电中.*42 秒前/);
  assert.match($('check-hide-power').textContent,/91%.*未充电.*5 秒/);
  assert.doesNotMatch($('check-frames').textContent,/增长/);
  l.running=false;l.power_age=null;await poll();
  assert.match($('check-power').textContent,/上次.*100%.*充电中/);
  l.route='phone';await poll();
  assert.doesNotMatch($('check-power').textContent,/100%/);
  assert.doesNotMatch($('check-hide-power').textContent,/91%/);
  l.route='direct';l.power.percent=120;l.before_hide.charge='private';await poll();
  assert.doesNotMatch($('check-power').textContent,/120%/);
  assert.doesNotMatch($('check-hide-power').textContent,/private|91%/);
});
test('telemetry ages out and the last phone session never implies current motion',async()=>{
  const {data,poll,$}=boot();await settle();
  const l=data.band.link={route:'phone',running:true,state:'ACK',ack:4,frames:84,light:'held',
    fresh:true,advancing:false,observed_sec:68,receipt_age:3,recoveries:1,reopen_attempts:2,hides:2,gaps:1};
  await poll();
  assert.ok(ids.includes('check-frames'));
  assert.match($('check-frames').textContent,/等待/);
  assert.match($('check-runtime').textContent,/1 分 8 秒/);
  assert.match($('check-recovery').textContent,/2.*1/);
  l.advancing=true;l.frame_run_sec=14;l.longest_run_sec=65;await poll();
  assert.match($('check-frames').textContent,/增长/);
  assert.match($('check-span').textContent,/本段 14 秒.*最长 1 分 5 秒/);
  assert.match($('link-motion').textContent,/3 秒/);
  l.fresh=false;l.receipt_age=22;await poll();
  assert.equal($('link-light').textContent,'未确认');
  assert.match($('link-state').textContent,/等待/);
  assert.doesNotMatch($('check-frames').textContent,/增长/);
  assert.doesNotMatch($('check-span').textContent,/14 秒/);
  assert.match($('check-span').textContent,/最长 1 分 5 秒/);
  l.running=false;l.state='OFF';l.end='exit';l.receipt_age=null;await poll();
  assert.equal($('link-data').hidden,true);
  assert.match($('check-runtime').textContent,/上次.*手机/);
  assert.match($('check-frames').textContent,/主动退出/);
  assert.equal($('check-link').textContent,'未联动');
  l.end='lost_process';await poll();
  assert.match($('check-frames').textContent,/意外中断/);
});

test('saved PC row stays distinct from a fresh Windows discovery and can be verified',async()=>{
  const {data,$,poll,requests,replies}=boot();await settle();
  data.desktopOnly=true;
  data.band.devices=[{...band,saved:true,saved_only:true}];await poll();
  assert.match($('pc-pair').textContent,/无系统记录|未列出/);
  assert.match($('pc-next').textContent,/已保存|本机记录/);
  assert.match($('band-badge').textContent,/本机记录/);
  assert.doesNotMatch($('band-detail').textContent,/Windows 有记录|在线|已连接/);
  assert.equal($('quick-band').disabled,false);
  assert.equal($('check-band').disabled,false);
  assert.ok($('pair-local').disabled);
  replies.checkBand=()=>({ok:true,authenticated:true,installed:false});
  await $('check-band').emit();
  const q=requests.find(x=>x.action==='checkBand');
  assert.deepEqual(Object.keys(q.args),['device_id']);
  assert.equal(q.args.device_id,band.device_id);
});
test('new binding stays locked for an existing, busy, previously approved or unselected band',async()=>{
  const {data,$,poll,requests}=boot();await settle();
  data.desktopOnly=true;
  const fresh={...band,remembered:false,saved:false,paired:false,pending:false};
  for(const fields of [{},{connected:true},{saved:true},{remembered:true},{paired:true},{pending:true},{protected_device:true}]){
    data.band.devices=[{...fresh,...fields}];await poll();
    assert.equal($('pair-local').disabled,true);
    if(fields.connected)for(const id of ['check-band','quick-band','link-band','install','open-band','upgrade'])assert.ok($(id).disabled,id);
    if(fields.pending)assert.ok($('quick-band').disabled);
  }
  data.band.devices=[{...fresh,saved:true,pending:true}];await poll();
  assert.match($('pc-grant').textContent,/待核验|待确认/);
  assert.ok($('quick-band').disabled);
  assert.equal($('check-band').disabled,false);
  assert.match($('pc-next').textContent,/验证连接/);
  assert.ok(requests.every(x=>x.action==='status'));
});
test('an explicit local enrollment uses a fresh discovery, no other inputs or app install',async()=>{
  const {data,$,poll,requests,replies}=boot();await settle();
  data.desktopOnly=true;
  const fresh={...band,remembered:false,saved:false,paired:false,pending:false,scan_change:'new'};
  data.band.devices=[fresh];await poll();
  assert.equal($('pair-local').disabled,true);
  replies.scan=()=>({...data,ok:true});
  await $('scan').emit();
  assert.equal($('pair-local').disabled,false);
  replies.pairLocalBand=()=>({ok:true,authenticated:true,installed:false,enrolled:true});
  await $('pair-local').emit();
  const q=requests.find(x=>x.action==='pairLocalBand');
  assert.deepEqual(Object.keys(q.args),['device_id']);
  assert.equal(q.args.device_id,band.device_id);
  assert.equal(requests.some(x=>/installBand|openBand|linkBand|updateBand/.test(x.action)),false);
  assert.ok($('pair-local').disabled);
});
test('a server-only reply cannot authorize, retry or launch',async()=>{
  const {data,$,poll,requests,replies}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,remembered:false,saved:false,pending:false,scan_change:'updated'}];
  await poll();replies.scan=()=>({...data,ok:true});await $('scan').emit();
  replies.pairLocalBand=()=>({ok:false,error:'SERVER_REQUIRED'});
  await $('pair-local').emit();
  assert.equal(requests.filter(x=>x.action==='pairLocalBand').length,1);
  assert.equal($('install').disabled,true);
  assert.equal($('pair-local').disabled,true);
  assert.match($('notice').textContent,/小米账号|云端/);
});


test('desktop shortcut only locates the band panel without starting scan, owner login, or a connection',async()=>{
  const {data,$,requests,poll,hostMessage,nav}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,connected:true}];
  let scrolled=0;
  $('direct-settings').scrollIntoView=()=>scrolled++;
  await poll();requests.length=0;
  hostMessage({event:'showBandSettings'});
  assert.equal(scrolled,1);
  assert.equal($('devices').hidden,false);
  assert.equal($('overview').hidden,true);
  assert.equal($('owner-band').textContent,'从小米账号导入');
  assert.equal($('owner-review').hidden,false);
  assert.deepEqual(requests.filter(r=>r.action!=='status'),[]);
  await nav.overview.emit();
  hostMessage({event:'showBandSettings'});
  assert.equal($('devices').hidden,true);
});

test('account import opens only on user action and sends no account data to the page',async()=>{
  const {data,$,requests,replies,poll,nav}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[];
  replies.ownerBand=()=>({authenticated:true,installed:false});
  await poll();await nav.devices.emit();
  assert.equal($('owner-band').hidden,false);
  assert.equal($('owner-band').disabled,false);
  assert.equal(requests.filter(x=>x.action==='ownerBand').length,0);
  await $('owner-band').emit();await settle();
  assert.deepEqual(requests.filter(x=>x.action==='ownerBand').map(x=>x.args),[{device_id:''}]);
  assert.ok(!requests.some(x=>['installBand','linkBand','pairLocalBand'].includes(x.action)));
  data.band.devices=[{...band,connected:true}];await poll();
  assert.equal($('owner-band').disabled,false);
  assert.equal($('owner-band').textContent,'从小米账号导入');
  assert.equal($('owner-review').hidden,false);
  assert.match($('owner-copy').textContent,/原连接/);
  replies.ownerBand=()=>({account_match:true});
  await $('owner-review').emit();await settle();
  assert.deepEqual(requests.filter(x=>x.action==='ownerBand').at(-1).args,{device_id:band.device_id,review:true});
  assert.ok(!requests.some(x=>['installBand','linkBand','pairLocalBand'].includes(x.action)));
  data.band.devices=[{...band,saved:true}];await poll();
  assert.equal($('owner-band').disabled,true);
  data.desktopOnly=false;data.band.devices=[];await poll();
  assert.equal($('owner-band').hidden,true);
});
test('account verification can directly open an existing pet without another action or physical pairing claim',async()=>{
  const {data,$,requests,replies,poll,nav}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,saved:false,connected:false,paired:false}];
  await poll();await nav.devices.emit();
  assert.equal($('owner-review').hidden,true);
  replies.ownerBand=()=>{
    data.band.devices=[{...band,connected:true,paired:false,saved:true}];
    data.band.link={route:'direct',running:true,fresh:true,state:'ACK',ack:2,light:'held',frames:8,last_event:'state',advancing:true,version:8};
    return {authenticated:true,installed:true,saved_target:band.device_id,installed_version:8,link:{route:'direct',running:true,state:'LINKED'}};
  };
  $('observe-return').checked=true;
  await $('owner-band').emit();await settle();await poll();
  assert.deepEqual(requests.filter(x=>x.action==='ownerBand').at(-1).args,{device_id:band.device_id,observe_only:true});
  assert.ok(!requests.some(x=>['checkBand','installBand','linkBand','openBand','pairLocalBand'].includes(x.action)));
  assert.equal($('pc-pair').textContent,'已直连');
  assert.equal($('pc-receipt').textContent,'已回应');
  assert.equal($('owner-entry').hidden,true);
});
test('single-device transfer stays native and only the selected label reaches the host',async()=>{
  const {data,$,requests,replies,poll,nav}=boot();await settle();
  data.desktopOnly=true;
  replies.importBand=()=>({authenticated:true,installed:true});
  await poll();await nav.devices.emit();requests.length=0;
  assert.equal($('import-band').disabled,false);
  assert.equal($('import-band').hidden,false);
  assert.match($('pc-next').textContent,/导入/);
  await $('import-band').emit();await settle();
  assert.deepEqual(requests.filter(x=>x.action==='importBand').map(x=>x.args),[{device_id:band.device_id}]);
  assert.doesNotMatch(markup,/name="authkey"|id="auth-key"|type="file"|name="device-qr"/i);
  data.band.devices=[];await poll();
  assert.equal($('import-band').disabled,false);
  await $('import-band').emit();await settle();
  assert.deepEqual(requests.filter(x=>x.action==='importBand').at(-1).args,{device_id:''});
  for(const part of [{connected:true},{saved:true},{pending:true}]){
    data.band.devices=[{...band,...part}];await poll();
    assert.equal($('import-band').disabled,true);
  }
  data.band.devices=[];await poll();
  data.band.devices=[band,{...band,device_id:'1234567812345679'}];await poll();
  assert.equal($('import-band').disabled,true);
  data.band.devices=[];data.desktopOnly=false;await poll();
  assert.equal($('import-band').hidden,true);
  assert.equal($('import-band').disabled,true);
});
test('direct import with no Windows row carries the check only to the next matching saved record',async()=>{
  for(const installed of [true,false]){
    const {data,$,requests,replies,poll,nav}=boot();await settle();
    data.desktopOnly=true;data.band.devices=[];await poll();await nav.devices.emit();
    const target={...band,device_id:'88881111ffff0022',saved_only:true,saved:true,pending:false};
    replies.importBand=()=>{
      data.band.devices=[target];
      return {authenticated:true,installed,installed_version:installed?8:null,saved_target:target.device_id};
    };
    requests.length=0;
    await $('import-band').emit();await settle();
    assert.equal($('device').value,target.device_id);
    assert.equal($('install').disabled,installed);
    assert.equal($('open-band').disabled,!installed);
    assert.ok(!requests.some(r=>['linkBand','checkBand','installBand','openBand'].includes(r.action)));
    assert.deepEqual(requests.filter(r=>r.action==='importBand').map(r=>r.args),[{device_id:''}]);
    data.band.devices=[];await poll();data.band.devices=[target];await poll();
    assert.ok($('open-band').disabled && $('install').disabled);
  }
});
test('no-target import cannot transfer a verification to an unrelated, missing or ambiguous record',async()=>{
  const target={...band,saved:true,saved_only:true,pending:false};
  const other={...target,device_id:'88881111ffff0022'};
  const ok={authenticated:true,installed:false,saved_target:target.device_id};
  for(const [rows,patch] of [[[other],{}],[[target,other],{}],[[target,target],{}],[[{...target,pending:true}],{}],
       [[{...target,saved:false}],{}],[[],{}],[[target],{authenticated:false}],[[target],{save_error:true}],
       [[target],{saved_target:undefined}],[[target],{saved_target:[target.device_id]}],[[target],{installed:null}]]){
    const {data,$,requests,replies,poll}=boot();await settle();
    data.desktopOnly=true;data.band.devices=[];await poll();
    replies.importBand=()=>{data.band.devices=rows;return {...ok,...patch};};
    await $('import-band').emit();await settle();
    if(rows.length>1 && !$('device').disabled){$('device').value=target.device_id;await $('device').emit('change');}
    assert.ok($('install').disabled && $('open-band').disabled);
    if(!rows.length){data.band.devices=[target];await poll();assert.equal($('install').disabled,true);}
    assert.ok(!requests.some(r=>['installBand','openBand','linkBand','checkBand'].includes(r.action)));
  }
});
test('a one-time check without a Windows record does not promise an immediately available install',async()=>{
  const {data,$,replies,poll}=boot();await settle();data.desktopOnly=true;data.band.devices=[];await poll();
  replies.importBand=()=>({authenticated:true,installed:false});
  await $('import-band').emit();await settle();
  assert.match($('notice').textContent,/本次未保存/);
  assert.ok($('install').disabled && $('open-band').disabled);
});
test('hangup smile expires on time even without another voice file change, a new call cancels its timer',async()=>{
  let now=300000;
  const {data,$,poll,timer}=boot(undefined,()=>now);await settle();
  const call={web:true,fresh:true,bound:true,running:true};
  data.voice={...call,state:'LOCAL_KEYWORD',expression:'done',expression_ms:1250};
  await poll();
  assert.match($('dock-expression').textContent,/完成/);
  const expire=timer(1250);assert.equal(typeof expire,'function');
  now+=1250;data.voice={...call,state:'LOCAL_KEYWORD'};
  expire();await settle();assert.doesNotMatch($('dock-expression').textContent,/完成/);
  data.voice={...call,state:'LOCAL_KEYWORD',expression:'done',expression_ms:2251};await poll();
  const old=timer(2251);data.voice={...call,state:'DIALING',expression:'waiting'};await poll();
  assert.equal(timer(2251),undefined);old();await settle();assert.match($('dock-expression').textContent,/等待/);
  data.band.link={state:'ACK',ack:1,route:'direct',running:true,fresh:false};
  await poll();assert.match($('dock-expression').textContent,/中断/);
});
test('voice overview separates detector activity, recovery and an actual call',async()=>{
  const {data,$,poll}=boot();await settle();
  const active={web:true,bound:true,fresh:true,running:true,state:'LOCAL_KEYWORD',hint:'SOUND',hits:2};
  data.voice={...active,setup:{page:4719,ready:5938,resume:11094},last_result:'ENDED'};await poll();
  assert.match($('wake-now').textContent,/有声音/);
  assert.match($('voice-detail').textContent,/11\.09 秒/);
  data.voice.hint='ENDING';await poll();assert.match($('wake-now').textContent,/末尾/);
  data.voice.hint='SIMILAR';await poll();assert.match($('wake-now').textContent,/近音/);
  delete data.voice.hint;await poll();assert.match($('wake-now').textContent,/可以唤醒/);
  data.voice.state='RELEASING';await poll();
  assert.match($('wake-now').textContent,/恢复/);
  assert.doesNotMatch($('voice-detail').textContent,/11\.09/);
  data.voice.state='SPEAKING';await poll();assert.doesNotMatch($('wake-now').textContent,/有声音|可以唤醒/);
  for (const change of [{web:false},{panel_only:true},{bound:false},{fresh:false},{running:false}]){
    data.voice={...active,...change};await poll();assert.equal($('wake-now').textContent,'');
  }
  data.voice=active;data.dock.online=false;await poll();assert.equal($('wake-now').textContent,'');
});
async function pcRelease() {
  const t=boot();await settle();
  t.data.desktopOnly=true;t.data.appVersion='1.0.2';
  t.data.updates={auto:false,checked:1900000000,problem:'',pc:'1.1.0',pcNew:true,petNew:false};
  t.replies.installDesktop=()=>({defer:true});
  t.click=async(id,trust=true)=>{t.$(id).events.click({isTrusted:trust});await settle();};
  await t.poll();await t.nav.diag.emit();
  return t;
}
test('desktop update acknowledges an actual first render and only then reports success',async()=>{
  const {$,data,replies,poll,hostMessage,requests}=await pcRelease();
  assert.ok(!requests.some(x=>x.action==='desktopRendered'));
  data.updates.pcNew=false;data.desktopStarting=true;
  replies.desktopRendered=()=>({defer:true});await poll();await poll();
  const ready=requests.filter(x=>x.action==='desktopRendered');
  assert.equal(ready.length,1);
  assert.deepEqual(ready[0].args,{});
  assert.doesNotMatch($('desktop-update-tip').textContent,/已更新/);
  hostMessage({id:ready[0].id,ok:true,accepted:true});await settle();
  assert.match($('notice').textContent,/已更新.*1\.0\.2/);
});
test('desktop update needs an explicit action, a real PC release and an idle desktop',async()=>{
  const {$,data,requests,click,poll}=await pcRelease();
  assert.ok($('release-install'),'show the desktop update button');
  assert.equal($('release-install').disabled,false);
  assert.match($('desktop-update-tip').textContent,/增量.*完整.*备份.*重启/);
  await click('release-install',false);
  for(const change of [{pcNew:false,petNew:true},{pc:'1.1.0.exe'},{problem:'network'},{checked:0}]){
    const before=data.updates;data.updates={...before,...change};await poll();
    assert.equal($('release-install').disabled,true);await click('release-install');data.updates=before;
  }
  data.voice={running:true,state:'SPEAKING',fresh:true};await poll();
  assert.equal($('release-install').disabled,true);await click('release-install');
  data.voice.running=false;await poll();
  $('keyword').value='大西瓜';await $('keyword').emit('input');
  assert.equal($('release-install').disabled,true);assert.match($('desktop-update-tip').textContent,/保存/);
  await $('discard').emit();assert.equal($('release-install').disabled,false);
  assert.ok(requests.every(x=>x.action==='status'));
});
test('desktop update displays only its own progress, fallback and cancellation',async()=>{
  const {$,click,requests,hostMessage}=await pcRelease();
  await click('release-install');await click('release-install');
  const installs=requests.filter(x=>x.action==='installDesktop');
  assert.equal(installs.length,1);assert.deepEqual(installs[0].args,{version:'1.1.0'});
  const id=installs[0].id;
  const step=(phase,value=0,total=0,to=id)=>hostMessage({event:'desktopUpdate',phase,value,total,id:to});
  assert.equal($('desktop-update-meter').hidden,false);
  assert.equal($('release-check').disabled,true);assert.equal($('release-cancel').disabled,false);
  step('delta',102400,409600);
  assert.match($('desktop-update-phase').textContent,/增量/);
  assert.match($('desktop-update-size').textContent,/100 KB.*400 KB.*25%/);
  step('full',0,1024,id+800);step('delta',409601,409600);step('invalid');
  assert.match($('desktop-update-size').textContent,/25%/);
  step('fallback');step('full',1048576,2097152);
  assert.match($('desktop-update-phase').textContent,/完整/);
  assert.match($('desktop-update-size').textContent,/50%/);
  await click('release-cancel',false);
  assert.ok(!requests.some(x=>x.action==='cancelDesktop'));
  await click('release-cancel');await click('release-cancel');
  assert.equal(requests.filter(x=>x.action==='cancelDesktop').length,1);
  hostMessage({id,ok:false,error:'UPDATE_CANCELLED'});await settle();
  assert.match($('desktop-update-tip').textContent,/已取消/);
  assert.equal($('desktop-update-meter').hidden,true);assert.equal($('release-install').disabled,false);
});
test('desktop update keeps restarting locked, gives actionable errors, and shows a verified start once',async()=>{
  const {$,click,requests,hostMessage,data,poll}=await pcRelease();
  for(const [code,expect] of [['UPDATE_MANUAL',/发布页/],['UPDATE_SIGNATURE',/签名/],['UPDATE_BUSY',/占用|正在/]]){
    await click('release-install');
    hostMessage({id:requests.findLast(r=>r.action==='installDesktop').id,ok:false,error:code});await settle();
    assert.match($('desktop-update-tip').textContent,expect);assert.equal($('release-install').disabled,false);
  }
  await click('release-install');
  const id=requests.findLast(r=>r.action==='installDesktop').id;
  hostMessage({id,event:'desktopUpdate',phase:'restart',value:0,total:0});
  assert.ok($('release-cancel').hidden || $('release-cancel').disabled);
  assert.match($('desktop-update-phase').textContent,/重启/);
  hostMessage({id,ok:true,restarting:true});await settle();
  assert.equal($('release-install').disabled,true);
  const fresh=await pcRelease();
  fresh.data.desktopUpdated=true;fresh.data.updates.pcNew=false;fresh.data.appVersion='1.1.0';await fresh.poll();
  assert.match(fresh.$('desktop-update-tip').textContent,/已更新.*1\.1\.0/);
  assert.equal(fresh.$('release-install').disabled,true);
});
test('the title bar identifies PC and band releases, never silently downloads or starts a check',async()=>{
  const {data,$,poll,requests}=boot();await settle();
  const badge=$('update-hint');
  assert.ok(badge.hidden);
  assert.ok(markup.indexOf('id="update-hint"')<markup.indexOf('id="fresh"'));
  const base={pc:'1.1.0',pet:'1.0.10',checked:1900000000,auto:false,due:false,problem:''};
  for(const [pcNew,petNew,label] of [[true,false,'电脑端有更新'],[false,true,'手环有更新'],[true,true,'2 项更新']]){
    data.updates={...base,pcNew,petNew};await poll();
    assert.equal(badge.hidden,false);
    assert.equal($('update-label').textContent,label);
    if(pcNew)assert.match(badge.attr['aria-label'],/电脑端 1\.1\.0/);
    if(petNew)assert.match(badge.attr['aria-label'],/手环 V1\.0\.10/);
    await badge.emit();assert.equal($('diag').hidden,false);
    assert.equal($('local-update').hidden,true);
  }
  data.updates.problem='network';await poll();
  assert.ok(badge.hidden);
  data.updates={...base,pcNew:false,petNew:false};await poll();
  assert.ok(badge.hidden);
  assert.ok(requests.every(x=>x.action==='status'));
});
test('bundled patch is visible offline for a confirmed older band and leads to its upgrade without installing it',async()=>{
  const {data,$,requests,poll}=boot();await settle();
  data.desktopOnly=true;
  data.band.devices=[{...band,saved:true,live_update:true,live_session:true}];
  data.updates={problem:'not_found',auto:false,pcNew:true,petNew:true};
  data.band.link={version:17,route:'direct',running:true,state:'ACK',ack:42,fresh:true,reported_face:'idle'};
  let jumped=0;
  $('direct-settings').scrollIntoView=()=>jumped++;
  await poll();
  assert.equal($('update-hint').hidden,false);
  assert.equal($('update-label').textContent,'手环可升级');
  assert.match($('update-hint').attr['aria-label'],/手环 V1\.0\.2/);
  assert.equal($('local-update').hidden,false);
  assert.match($('local-update-note').textContent,/V1.*V1\.0\.2/);
  assert.ok(!$('release-dot').hidden);
  await $('update-hint').emit();
  assert.equal(jumped,1);assert.equal($('devices').hidden,false);assert.equal($('quick-upgrade').disabled,false);
  data.updates={problem:'',auto:false,pcNew:true,petNew:false,pc:'1.1.0',checked:1900000000};
  await poll();
  assert.equal($('update-label').textContent,'2 项更新');
  await $('update-hint').emit();assert.equal($('diag').hidden,false);assert.ok(!$('local-update').hidden);
  await $('local-update-open').emit();assert.equal(jumped,2);
  data.updates={problem:'network',pcNew:false,petNew:false};
  const active=data.band.link;
  for(const patch of [{version:19},{version:20},{version:null},{version:0},{fresh:false},{running:false},{ack:0},{state:'ERROR'},{route:'phone'}]){
    data.band.link={...active,...patch};await poll();
    assert.ok($('update-hint').hidden,JSON.stringify(patch));assert.ok($('local-update').hidden);
  }
  assert.ok(requests.every(x=>x.action==='status'));
});
test('a recent verified installation can advertise its patch, never a historical version alone',async()=>{
  const {data,$,requests,poll,replies}=boot();await settle();
  data.desktopOnly=true;data.band.devices=[{...band,saved:true}];
  data.band.link={version:17,route:'direct',running:false,state:'OFF',ack:3};
  await poll();assert.ok($('update-hint').hidden);
  replies.checkBand=()=>({authenticated:true,installed:true,installed_version:17});
  await $('check-band').emit();await settle();await poll();
  assert.ok(!$('update-hint').hidden);
  assert.ok(!requests.some(x=>x.action==='updateBand'));
  data.band.devices=[];await poll();assert.ok($('update-hint').hidden);
});
test('releases are opt-in, never interrupt calls and separate the two version numbers',async()=>{
  const {data,$,requests,replies,poll}=boot();await settle();
  const config={repo:'DocWorkBox/OrbitDesk',auto:true,pc:'1.6.2',pet:3,checked:1900000000,pcNew:true,petNew:true,due:true};
  data.updates={...config};data.voice.running=true;data.voice.state='SPEAKING';data.voice.fresh=true;
  replies.autoRelease=()=>({updates:data.updates={...config,due:false}});
  await poll();
  assert.equal(requests.some(r=>r.action==='autoRelease'),false);
  assert.equal($('release-check').disabled,true);
  data.voice.state='LOCAL_KEYWORD';await poll();await settle();await poll();
  assert.equal(requests.filter(r=>r.action==='autoRelease').length,1);
  assert.match($('release-desktop').textContent,/1\.6\.2/);
  assert.match($('release-pet').textContent,/V3/);
  assert.equal($('release-dot').hidden,false);
  assert.equal($('release-page').hidden,false);
  assert.equal($('release-auto').checked,true);
  data.updates.problem='network';data.updates.pcNew=data.updates.petNew=false;await poll();
  assert.equal($('release-dot').hidden,true);
  assert.match($('release-result').textContent,/网络/);
  assert.doesNotMatch($('release-result').textContent,/最新/);
  assert.ok(requests.every(r=>['autoRelease','status'].includes(r.action)));
});
test('official update source is supplied on first launch, with no setup form or user-provided address',async()=>{
  const {data,$,requests,replies,poll}=boot();await settle();
  data.updates={auto:false,repo:'DocWorkBox/OrbitDesk',due:false};await poll();
  assert.doesNotMatch(markup,/id="release-(repo|save|clear)"/);
  assert.equal($('release-source').textContent,'DocWorkBox/OrbitDesk');
  assert.equal($('release-page').hidden,false);
  assert.equal($('release-check').disabled,false);
  assert.equal($('release-auto').checked,false);
  const act=async(id,trust=true,kind='click')=>{await $(id).events[kind]({isTrusted:trust});await settle();};
  await act('release-check',false);await act('release-page',false);
  assert.ok(requests.every(q=>q.action==='status'));
  replies.checkRelease=()=>({updates:data.updates={...data.updates,problem:'not_found'}});
  await act('release-check');
  assert.equal(requests.filter(r=>r.action==='checkRelease').length,1);
  assert.match($('release-result').textContent,/尚未公开|尚未发布|未开放/);
  assert.doesNotMatch($('release-result').textContent,/作者名|仓库名|填写/);
  replies.showReleases=()=>({opened:true});await act('release-page');
  assert.deepEqual(requests.at(-1).args,{});
  replies.saveRelease=args=>({updates:data.updates={...data.updates,...args,due:false}});
  $('release-auto').checked=true;await act('release-auto',true,'change');
  assert.deepEqual(requests.find(r=>r.action==='saveRelease').args,{auto:true});
  $('release-auto').checked=false;await act('release-auto',true,'change');
  await poll();assert.equal($('release-auto').checked,false);
  assert.equal(requests.filter(r=>r.action==='autoRelease').length,0);
  assert.ok(requests.every(r=>!('repo' in r.args) && !('url' in r.args)));
});

test('motion is easy to find before linking, with a safe keyboard page shortcut',async()=>{
  const {data,$,requests,poll,nav}=boot();await settle();
  const location=markup.indexOf('id="gesture-row"');
  assert.ok(location>markup.indexOf('id="link-title"') && location<markup.indexOf('id="auto-band-row"'));
  assert.ok(location<markup.indexOf('id="link-data"'));
  const btn=$('keys-gesture'), row=$('gesture-row'), toggle=$('gesture-control');
  assert.ok(markup.slice(markup.indexOf('id="keys"'),markup.indexOf('id="quiet-standby"')).includes('id="keys-gesture"'));
  assert.ok(!row.hidden && $('link-data').hidden && toggle.disabled && toggle.hidden && $('gesture-upgrade').hidden);
  assert.match($('gesture-hint').textContent,/摇晃.*微笑/);
  assert.match($('gesture-status').textContent,/直连.*V1/);
  let opened=0,focused=0,upgrades=0;
  row.scrollIntoView=()=>{++opened;};
  row.focus=opt=>{assert.ok(opt?.preventScroll);++focused;};
  $('direct-settings').scrollIntoView=()=>{++upgrades;};
  await nav.keys.emit();
  await btn.emit();
  assert.equal(opened,1);assert.equal(focused,1);assert.equal($('devices').hidden,false);
  const l=data.band.link={route:'direct',state:'STARTING',running:true};
  await poll();assert.ok(!row.hidden && toggle.hidden && toggle.disabled);
  assert.match($('gesture-status').textContent,/等待.*回执/);
  Object.assign(l,{version:16,state:'ACK',ack:5,fresh:true});
  await poll();assert.ok(!$('gesture-upgrade').hidden);
  await $('gesture-upgrade').emit();assert.equal(upgrades,1);
  Object.assign(l,{version:17,sense:'off',fresh:true});
  await poll();assert.ok(!toggle.hidden && !toggle.disabled && $('gesture-upgrade').hidden);
  l.running=false;
  await poll();assert.ok(!row.hidden && toggle.disabled && toggle.hidden);
  assert.ok(!requests.some(q=>['setMotion','linkBand','unlinkBand','checkBand','installBand','updateBand'].includes(q.action)));
});

test('V1 patch sensitivity is only sent by a trusted, live direct choice',async()=>{
  const {data,$,requests,replies,poll}=boot();await settle();
  const link=data.band.link={running:true,state:'ACK',route:'direct',fresh:true,version:18,
    ack:6,sense:'listening',sense_requested:true,motion_level:1,gesture:'tap',gesture_at:'2026-12-23T05:44:28.811Z'};
  await poll();
  const level=$('motion-level'),row=$('motion-settings');
  assert.ok(!row.hidden && !level.disabled);
  assert.equal(level.value,'1');
  assert.doesNotMatch($('gesture-status').textContent,/轻敲|微笑/);
  assert.match($('gesture-hint').textContent,/升级.*微笑/);
  Object.assign(link,{version:19,gesture:'shake',gesture_face:'done',reported_face:'working'});
  await poll();
  assert.match($('gesture-hint').textContent,/摇晃.*完成.*通话/);
  assert.match($('gesture-status').textContent,/摇晃.*微笑.*44:28/);
  assert.doesNotMatch($('gesture-status').textContent,/抬眉|屏幕已|轻敲/);
  assert.doesNotMatch(markup,/轻敲/);
  assert.equal(requests.filter(x=>x.action==='setMotion').length,0);
  level.value='2';await level.events.change({isTrusted:false});await settle();
  assert.equal(requests.filter(x=>x.action==='setMotion').length,0);
  replies.setMotion=args=>{link.motion_level=args.level;return {queued:true}};
  level.value='2';await level.events.change({isTrusted:true});await settle();await poll();
  assert.deepEqual(requests.filter(x=>x.action==='setMotion').map(x=>x.args),[{enabled:true,level:2}]);
  assert.equal(level.value,'2');
  for(const change of [{fresh:false},{sense_requested:false},{version:17},{route:'phone'},{version:20}]){
    const old={...link};Object.assign(link,change);await poll();
    assert.ok(row.hidden || level.disabled);
    level.value='0';await level.events.change({isTrusted:true});await settle();
    Object.assign(link,old);
  }
  assert.equal(requests.filter(x=>x.action==='setMotion').length,1);
});

test('motion never presents a sensor switch on unsupported channels or future apps',async()=>{
  const {data,$,requests,poll}=boot();await settle();
  const l=data.band.link={route:'phone',version:17,state:'ACK',running:true,fresh:true,ack:14,sense:'listening'};
  const status=$('gesture-status');
  for(const [route,version,expected] of [['phone',17,/电脑直连/],['direct',20,/当前版本/],['direct',null,/回执/],['direct','16',/回执/]]){
    Object.assign(l,{route,version});await poll();
    assert.ok(!$('gesture-row').hidden && $('gesture-control').disabled && $('gesture-control').hidden && $('gesture-upgrade').hidden);
    assert.ok(!status.hidden);assert.match(status.textContent,expected);
    assert.notEqual(status.dataset.sense,'listening');
  }
  assert.ok(!requests.some(q=>q.action==='setMotion'));
});

test('gesture switch follows its direct worker, warned on missing sensor, no writes on refresh',async()=>{
  const {data,$,poll,requests,replies}=boot();await settle();
  const row=$('gesture-row'), toggle=$('gesture-control'), status=$('gesture-status');
  const link=data.band.link={running:true,state:'ACK',route:'direct',ack:7,fresh:true,version:16};
  await poll();assert.ok(!row.hidden && toggle.disabled && toggle.hidden);
  assert.ok(!$('gesture-upgrade').hidden);
  assert.match($('gesture-hint').textContent,/0\.3\.0.*V1/);
  toggle.checked=true;await toggle.events.change({isTrusted:true});await settle();
  assert.ok(!requests.some(q=>['setMotion','updateBand','linkBand'].includes(q.action)));
  link.route='phone';await poll();assert.ok(!row.hidden && toggle.disabled && toggle.hidden && $('gesture-upgrade').hidden);
  Object.assign(link,{route:'direct',version:17,sense:'off',command_face:'thinking',command_stage:'sent_to_band'});
  await poll();
  assert.ok(!row.hidden && !toggle.disabled && !toggle.checked && !toggle.hidden && $('gesture-upgrade').hidden);
  assert.match($('gesture-hint').textContent,/摇晃.*微笑/);
  assert.match($('receipt-status').textContent,/思考.*已发给手环/);
  assert.equal(requests.filter(q=>q.action==='setMotion').length,0);
  toggle.checked=true;await toggle.events.change({isTrusted:false});await settle();
  assert.equal(requests.filter(q=>q.action==='setMotion').length,0);
  replies.setMotion=({enabled})=>{link.sense_requested=enabled;return {queued:true}};
  toggle.checked=true;await toggle.events.change({isTrusted:true});await settle();await poll();
  assert.deepEqual(requests.filter(q=>q.action==='setMotion').map(q=>q.args.enabled),[true]);
  Object.assign(link,{sense_requested:true,sense:'listening',gesture:'shake',command_stage:'device_confirmed'});
  await poll();assert.ok(toggle.checked);assert.match(status.textContent,/摇晃/);
  assert.match($('receipt-status').textContent,/思考.*手环已确认/);
  link.sense='unavailable';await poll();assert.match(status.textContent,/不可用/);
  link.fresh=false;await poll();assert.ok(!toggle.disabled);
  toggle.checked=false;await toggle.events.change({isTrusted:true});await settle();
  assert.deepEqual(requests.filter(q=>q.action==='setMotion').map(q=>q.args.enabled),[true,false]);
  link.running=false;await poll();assert.ok(!row.hidden && toggle.disabled && toggle.hidden && !toggle.checked);
  assert.equal($('receipt-status').textContent,'');
});
