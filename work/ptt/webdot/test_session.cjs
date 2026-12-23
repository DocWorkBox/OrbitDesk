const test=require("node:test"),assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
const script=fs.readFileSync(__dirname+"/dot-session.js","utf8");
function turn(labels,action='DIAL',path='/dots/personal',phase='READY',nickname='Nova',scope={}) {
  let armed=0,pressed=0;
  const win={__orbitDock:{arm(){armed++;return true},status:()=>phase}};
  const buttons=labels.map(s=>({innerText:s,closest:sel=>scope.ancestor && sel.includes(scope.ancestor)?{}:null,getClientRects:()=>[{}],
    getBoundingClientRect:()=>({height:24,width:82,top:42,left:840,bottom:66,...scope.rect}),
    getAttribute:k=>scope[k] || null,click(){pressed++}}));
  const header={childElementCount:0,textContent:scope.header || nickname,closest:()=>null,getAttribute:()=>null,
    getBoundingClientRect:()=>({height:24,width:82,top:42,left:470,bottom:66})};
  const ctx=vm.createContext({location:{origin:'https://chatgpt.com',pathname:path},
    window:win,self:win,top:win,innerWidth:1000,innerHeight:740,document:{querySelectorAll:q=>q.includes('h1')?[header,...buttons]:buttons},getComputedStyle:()=>({visibility:'visible'})});
  const result=vm.runInContext(script,ctx)(action,'/dots/personal',nickname,vm.runInContext(identify,ctx));
  return {result,armed,pressed};
}
test('rejects different personal Dot',()=>assert.equal(turn(['通话'],'DIAL','/dots/second').pressed,0));
test('same route with newly selected name is rechecked at dial time',()=>{
  assert.deepEqual(turn(['发起通话'],'DIAL','/dots/personal','READY','青禾',{header:'小舟'}),
    {result:'NO_DOT_CALL',armed:0,pressed:0});
});
test('ordinary speech input never calls',()=>assert.equal(turn(['使用语音','Start voice','语音输入']).armed,0));
test('ambiguous and active call guards',()=>{
  assert.equal(turn(['Call','通话']).result,'AMBIGUOUS');
  assert.equal(turn(['Call','挂断']).pressed,0);
});
test('standby header check does not even enumerate audio devices',()=>{
  assert.deepEqual(turn(['通话'],'CHECK','/dots/personal','IDLE'),{result:'PRESENT',armed:0,pressed:0});
  assert.equal(turn(['通话'],'CHECK','/dots/personal','IDLE','青禾',{header:'其他'}).result,'NO_DOT_CALL');
  assert.equal(turn(['通话','呼叫'],'CHECK','/dots/personal','IDLE').result,'AMBIGUOUS');
  assert.equal(turn(['通话','挂断'],'CHECK','/dots/personal','IDLE').result,'IN_USE');
});
test('unknown verbs, early probe and dial cannot prepare audio',()=>{
  for(const cmd of ['PROBE','DIAL','STANDBY','WRONG']){
    const r=turn(['通话'],cmd,'/dots/personal','IDLE');
    assert.ok(['IDLE','INVALID_STATE'].includes(r.result));
    assert.equal(r.armed+r.pressed,0);
  }
});
test('probe never dials',()=>assert.deepEqual(turn(['通话'],'PROBE'),{result:'READY',armed:0,pressed:0}));
test('only one opted-in dial on target',()=>assert.deepEqual(turn(['Call Nova']),{result:'DIALING',armed:1,pressed:1}));
test('offline dock blocks every dial',()=>assert.equal(turn(['发起通话'],'DIAL','/dots/personal','OFFLINE').pressed,0));
test('call must belong to the same visible header used at binding',()=>{
  for(const scope of [{ancestor:'aside'},{ancestor:'nav'},{ancestor:'article'},{ancestor:'sidebar'},
        {ancestor:'data-message-id'},{ancestor:'role="dialog"'},{rect:{top:470,bottom:490}},
        {rect:{left:30}},{rect:{left:1120}},{rect:{width:0}},{rect:{top:-60,bottom:-25}}]) {
    const sample=turn(['发起通话'],'DIAL','/dots/personal','READY','青禾',scope);
    assert.deepEqual(sample,{result:'NO_DOT_CALL',armed:0,pressed:0},JSON.stringify(scope));
  }
});
test('a mismatched named call cannot be overridden by a test id or another generic label',()=>{
  for(const scope of [{'data-testid':'dot-call-button'},{'title':'Call'},{'aria-label':'发起通话'}]) {
    const sample=turn(['与 阿离 通话'],'DIAL','/dots/personal','READY','青禾',scope);
    assert.deepEqual(sample,{result:'NO_DOT_CALL',armed:0,pressed:0},JSON.stringify(scope));
  }
  assert.equal(turn(['Call your Dot']).pressed,1);
});
test('call labels are matched against the opted-in nickname, including punctuation',()=>{
  const dial=(text,name)=>turn([text],'DIAL','/dots/personal','READY',name).pressed;
  assert.equal(dial('和 小舟 通话','小舟'),1);
  assert.equal(dial('Call Ari (QA)+','Ari (QA)+'),1);
  assert.equal(dial('Call Nova','Ari'),0);
  assert.equal(dial('Call Zoe','.*'),0);
  assert.equal(dial('发起通话',''),0);
});
const identify=fs.readFileSync(__dirname+'/identity.js','utf8');
function checkIdentity(name,header,title,article=false,extra={},nameProps={}){
  const win={};
  const rect=()=>({height:24,width:82,top:42,left:480,bottom:66});
  const text={getBoundingClientRect:rect,closest:()=>article?{}:null,childElementCount:0,textContent:header,getAttribute:()=>null,...nameProps};
  const phone={getBoundingClientRect:rect,childElementCount:0,closest:()=>null,textContent:'',getAttribute:k=>k==='aria-label'?title:null,...extra};
  const check=vm.runInNewContext(identify,{location:{origin:'https://chatgpt.com'},self:win,top:win,innerWidth:1000,
    document:{querySelectorAll:q=>q.includes('h1')?[text,phone]:[phone]},getComputedStyle:e=>({visibility:'visible',...e.mockStyle})});
  return typeof check==='function'?check(name):check;
}
test('only a readable nickname can identify the personal Dot during transitions',()=>{
  const dim={mockStyle:{opacity:'0'}};
  const cases=[dim,{mockStyle:{opacity:'0.02'}},{parentElement:dim},
    {parentElement:{mockStyle:{contentVisibility:'hidden'}}},
    {childElementCount:1,childNodes:[{nodeType:1,childElementCount:0,textContent:'青禾',...dim}]}];
  for(const props of cases)assert.equal(checkIdentity('青禾','青禾','发起通话',false,{},props),'PHONE_ONLY');
  const visible={childElementCount:1,childNodes:[
    {nodeType:3,nodeValue:'青禾'},{nodeType:1,childElementCount:0,textContent:' ›',...dim}]};
  assert.equal(checkIdentity('青禾','青禾 ›','发起通话',false,{},visible),'VERIFIED');
});
test('a transparent call control does not count even with its normal accessible label',()=>{
  const dim={mockStyle:{opacity:'0'}};
  for(const props of [dim,{parentElement:dim},{mockStyle:{display:'none'}}])
    assert.equal(checkIdentity('青禾','青禾','发起通话',false,props),'NAME_ONLY');
});
test('nickname identity follows the visible selection across scripts and punctuation',()=>{
  const pairs=[['Dot','Dot'],['Dots','Dots'],['阿梓','阿梓'],['星  禾','星 禾'],['Kite','kItE'],['Màya','Ma\u0300ya'],
    ['山雀🐦','山雀🐦'],["O'Neil","O'Neil"],['A+B (QA)','A+B (QA)'],['禾 "青"','禾 "青"'],['夏·一','夏·一'],
    ['星星','星星'],['あすか','あすか'],['나비','나비'],['Neo_2','Neo_2'],['星'.repeat(64),'星'.repeat(64)]];
  for(const [name,display] of pairs){
    for(const phrase of ['发起通话','开始语音通话','Call your dot','Call '+display,'与 '+display+' 通话','呼叫 '+display]){
      assert.equal(checkIdentity(name,display+' ›',phrase),'VERIFIED');
      assert.equal(checkIdentity(name,display+' ›',phrase,true),'PHONE_ONLY');
      assert.equal(checkIdentity(name,'其他名字',phrase),'PHONE_ONLY');
      assert.equal(turn([phrase],'CHECK','/dots/personal','IDLE',name,{header:display}).result,'PRESENT');
      assert.equal(turn([phrase],'DIAL','/dots/personal','READY',name,{header:'其他名字'}).pressed,0);
    }
  }
});
test('old title cannot override the visible name or a hidden child call label',()=>{
  const stale={getAttribute:k=>k==='title'?'青禾':null};
  assert.equal(checkIdentity('青禾','芦苇','发起通话',false,{},stale),'PHONE_ONLY');
  assert.equal(checkIdentity('青禾','','发起通话',false,{},stale),'VERIFIED');
  const props={innerText:'发起通话',childElementCount:1,childNodes:[{nodeType:1,childElementCount:0,
                 textContent:'发起通话',mockStyle:{opacity:'0'}}]};
  assert.equal(checkIdentity('青禾','青禾','',false,props),'NAME_ONLY');
});
test('binding detects only the user-confirmed name in the Dot header',()=>{
  assert.equal(checkIdentity('青禾','青禾 ›','与 青禾 通话'),'VERIFIED');
  assert.equal(checkIdentity('Ari (QA)+','Ari (QA)+','Call Ari (QA)+'),'VERIFIED');
  assert.equal(checkIdentity('Nova','Nova','发起通话'),'VERIFIED');
  assert.equal(checkIdentity('阿离','Nova','发起通话'),'PHONE_ONLY');
  assert.equal(checkIdentity('明明','明明','发起通话',true),'PHONE_ONLY');
  assert.equal(checkIdentity('','Nova','发起通话'),'INVALID_NAME');
  assert.equal(checkIdentity('X\u202eY','X\u202eY','发起通话'),'INVALID_NAME');
});
test('binding and dial agree on visible text-only call buttons and mismatched names',()=>{
  assert.equal(checkIdentity('张三','张三','',false,{innerText:'发起通话'}),'VERIFIED');
  assert.equal(checkIdentity('张三','张三','呼叫 李四',false,{innerText:'通话'}),'NAME_ONLY');
  assert.equal(checkIdentity('张三','张三','呼叫 李四',false,{getAttribute:k=>k==='data-testid'?'dot-call-button':k==='aria-label'?'呼叫 李四':null}),'NAME_ONLY');
});
