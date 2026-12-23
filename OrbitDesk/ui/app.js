'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const each = (selector, fn) => document.querySelectorAll(selector).forEach(fn);
  const put = (id, value) => { $(id).textContent = String(value); };
  function icon(name) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns,'svg'), use = document.createElementNS(ns,'use');
    svg.setAttribute('aria-hidden','true');
    use.setAttribute('href','icons.svg#'+name);
    svg.append(use);
    return svg;
  }
  each('[data-icon]', i => i.replaceWith(icon(i.dataset.icon)));
  const host = window.chrome?.webview;
  host?.addEventListener('sharedbufferreceived', async event => {
    if(event.additionalData==='OrbitModel'){
      const view=event.getBuffer();
      let copy;
      try{
        if(view.byteLength<=28 || view.byteLength>10*1024*1024)return;
        copy=view.slice(0);
      }finally{host.releaseBuffer(view);}
      try{
        const studio=await import('./studio.js');
        await studio.mount(copy);
      }catch{
        $('dock-model').dataset.model='fallback';
      }
      return;
    }
    if (event.additionalData !== 'MiSansVF') return;
    const buffer = event.getBuffer();
    try {
      if (buffer.byteLength !== 20093424) return;
      const typeface = new FontFace('Orbit MiSans', buffer, { weight: '100 900', style: 'normal' });
      await typeface.load();
      document.fonts.add(typeface);
    } catch {
      // CSS also defines a system fallback for unsupported runtimes.
    } finally {
      host.releaseBuffer(buffer);
    }
  });
  const pending = new Map();
  const regularBuild=19;
  const tunedMotion=v=>v===18 || v===regularBuild;
  const motionBuild=v=>v===17 || tunedMotion(v);
  // Retail labels and internal install ordering are intentionally separate.
  const previewNames=['0.1.7','0.1.8','0.1.9','0.2.0','0.2.1','0.2.2','0.2.3','0.2.4','0.3.0'];
  const fullGallery=v=>v===16 || motionBuild(v);
  const petName=v=>v===regularBuild?'V1.0.2':v===18?'V1.0.1':v===17?'V1':Number.isInteger(v) && v>=8 && v<=16?previewNames[v-8]:'其他版本';
  const cacheBuild=v=>[10,12,14,15,16,17,18,regularBuild].includes(v);
  const pages = {overview:'我的桌搭',devices:'设备连接',voice:'Dot 通话',keys:'按键与唤醒',faces:'表情库',diag:'维护与诊断'};
  const validWord = value=>typeof value==='string' && value.length<=40 &&
    (/^[\u4e00-\u9fff]{2,8}$/.test(value) || (/[a-z]/i.test(value) &&
      /^[a-zA-Z\u4e00-\u9fff]+(?: [a-zA-Z\u4e00-\u9fff]+)*$/.test(value) &&
      (value.match(/[a-z]+/gi)||[]).length<=6 && (value.match(/[\u4e00-\u9fff]/g)||[]).length<=8));
  const compactWord = value=>value.replace(/[\s,，]+/gu,' ').trim().replace(/(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff])/gu,'');
  const keys = ['none','call','face','hangup','toggle'];
  const labels = {idle:'待机',thinking:'思考',working:'工作',waiting:'等待',done:'完成',interrupted:'中断'};
  const states = {
    OFF:'已停止',KEY_CHECK:'按键测试中',WORD_CHECK:'唤醒词测试中',INPUT_RESUME:'正在恢复本地待机',MANUAL:'手动操作中',LOCAL_KEYWORD:'本地监听中',BUTTON_READY:'按键待机',LOCKED:'电脑已锁屏',MIC_BUSY:'桌搭麦克风占用',
    PANEL_READY:'等待呼叫',PANEL:'面板呼叫',PANEL_TIMEOUT:'面板等待超时',
    AUDIO_BUSY:'桌搭扬声器占用',OTHER_INPUT:'输入设备不符',OTHER_OUTPUT:'输出设备不符',DOCK_OFFLINE:'等待桌搭',NO_METER:'音频不可用',CHECK_DEFAULT_OUTPUT:'请检查默认输出',
    RECONNECTING:'正在回连',RECONNECTED:'音频已回连',DEFAULT_CHANGED:'默认设备变化',NO_DOCK_PAIR:'请核对蓝牙配对',
    WAIT_FOR_USER_CALL:'等待接通',KEYWORD:'检测到唤醒词',KEY:'收到按键',TRAY:'收到托盘呼叫',SPEAKING:'检测到输出信号',
    LISTENING:'双向音频已建立',MIC_ONLY:'已收音，等待播放',RELEASING:'正在结束',STARTING:'正在启动',
    RETRY:'准备重试',NOT_READY:'尚未就绪',CHECK_REQUIRED:'请检查音频设置',RESTORED:'已恢复音频',
    DIALING:'正在拨号',WEB_NOT_READY:'通话页未就绪',NO_DOT_CALL:'未找到通话入口',NOT_BOUND:'尚未绑定',
    LOGIN_REQUIRED:'需要重新登录',HOST_ERROR:'通话窗口异常',READY:'已就绪',NO_DUPLEX:'未建立双向音频',
    ROUTE_CONFLICT:'音频设备冲突',DIAL_REFUSED:'未能拨号',MEDIA_LOST:'音频已中断',CALL_LIMIT:'已达到通话时限',
    STOPPED:'已停止',CANCELLED:'已取消',ENDED:'已结束',NO_CALL:'未接通',PAUSED:'已暂停',IDLE:'待机',
    ROTATE:'正在刷新待机',CONNECTING_DOT:'正在连接 Dot',CLOSED:'通话窗口已关闭',HOST_TIMEOUT:'通话窗口未响应',DETECTOR_STALLED:'唤醒检测中断',
    OTHER_DEVICE:'音频使用了其他设备',METER_UNAVAILABLE:'音频检测不可用',MEDIA_UNAVAILABLE:'媒体接口不可用',
    AMBIGUOUS:'无法确定通话入口',NOT_LOADED:'对话页未加载',OFFLINE:'桌搭音频不可用',DIFFERENT_PAGE:'会话不匹配',
    PREPARING:'检查桌搭音频',MIC_ERROR:'麦克风异常',MIC_TIMEOUT:'未收到声音数据',WEB_RETRY:'正在重试通话页',
    PAGE_NETWORK:'通话页面未连上',
    PAGE_CERTIFICATE:'Dot 证书验证失败',
    DOCK_CHANGED:'核对桌搭配对',IN_USE:'已在通话中',STALE:'呼叫已超时',SETTINGS_UNAVAILABLE:'待机设置异常',
    WEB_MULTIPLE:'多个可选设备',WEB_PAIR:'找不到桌搭音频',WEB_INPUT:'缺少麦克风',WEB_OUTPUT:'缺少扬声器',
    WEB_LABELS:'无法识别设备名',WEB_ROUTE:'无法指定输出'
  };
  const errors = {
    AUTH_REJECTED:'手环没有同意验证。已停止，未请求安装或打开应用。',
    DEVICE_CHANGED:'目标记录和原手环不一致。已停止连接，请核对设备。',
    ENROLL_PROTECTED:'这只手环有使用记录或已连接。请保留原绑定，不要切换或重置。',
    SERVER_REQUIRED:'手环要求小米云端授权。星眸尚未接通该服务，已停止本地绑定。请保留原绑定。',
    LOCAL_UNSUPPORTED:'手环未提供本地按键确认方式。已停止，不会改用其他绑定方式。',
    BIND_DECLINED:'手环没有确认本地绑定。不会自动重试。',
    BIND_UNCERTAIN:'手环可能已接受绑定。本机保留了待核验记录，请只点「验证连接」，不要再次绑定。',
    NO_FRESH_SCAN:'这次查找已失效。无需切换手环，可重新点「查找手环」。',
    CHECK_FACE_LINK:'请保持桌宠在前台，等待新的保亮回执后再轮测。',
    PREVIEW_BUSY:'这次预览指令没有写入。请稍后重试。',
    PLUGIN_PATH:'请使用本地普通目录中的星眸桌搭安装版。无法在当前路径生成插件。',
    PLUGIN_FILES:'本机插件目录已变化，已保留原文件。请在确认来源后核对插件目录和星眸安装位置。',
    PLUGIN_CONFLICT:'同名插件或来源指向了其他位置。请在 Codex 核对，星眸不会替换它。',
    PLUGIN_CLI:'当前未找到经过此版本核验的 Codex CLI。可使用手动配置。',
    PLUGIN_COMMAND:'没有确认 Codex 已完成操作。请先查看本地插件和来源列表，避免重复安装。',
    PLUGIN_DISABLED:'插件已安装但被停用。请在 Codex 中核对是否需要启用。',
    OFFLINE:'当前页面没有连接到星眸桌搭程序。请从桌面应用打开。',TIMEOUT:'操作尚未返回结果。请刷新状态，再决定是否重试。',
    OWNER_D00:'D00 · 本次操作未完成，请保留原连接。',OWNER_D01:'D01 · 登录超时或网络不可用。',
    OWNER_D02:'D02 · 登录地址无法确认，已停止。',OWNER_D03:'D03 · WebView2 私密窗口未就绪。',
    OWNER_D04:'D04 · 小米页面加载失败，请检查网络和系统时间。',OWNER_D05:'D05 · 小米要求额外身份验证。',
    OWNER_D06:'D06 · 小米未提供可用的设备清单或授权。',OWNER_D07:'D07 · 无法唯一匹配这只小米手环 9 NFC。',
    OWNER_D08:'D08 · 暂未完成手环验证，请保留原绑定。',OWNER_D09:'D09 · 请检查本机授权是否已经保存。',
    OWNER_D10:'D10 · 未取得与本次登录对应的小米二维码。',OWNER_D11:'D11 · 网页跳转异常，请改用小米二维码。',
    OWNER_D12:'D12 · 小米等待确认的地址无法核实。',OWNER_D13:'D13 · 小米服务回调地址无法核实。',
    OWNER_D14:'D14 · 设备列表请求发生意外跳转，已停止。',
    CANCELLED:'已取消操作。',USER_KEY_REQUIRED:'请在本机授权窗口填写这只手环的设备授权。',
    SAVED_AUTH_UNAVAILABLE:'当前用户无法读取已保存的授权。可重新输入，验证成功后再保存。',
    AUTH_STORE_FAILED:'无法修改本机授权，请检查当前用户的存储权限。',
    DESKTOP_INTEGRITY:'本机文件未通过校验。请核对安装来源，在新目录中重新安装或解压完整包。',
    NO_DOCK_PAIR:'没有找到所选的桌搭。请检查 Windows 蓝牙配对。',
    CHOOSE_DOCK:'请在设备连接页选择已配对的桌搭。',
    DETACH_DOT:'更换桌搭前，请先结束通话、停止待机并解除本机的 Dot 绑定。',
    PANEL_BUSY:'通话组件正在切换状态或无法打开。请核对桌搭、Dot 登录和音频占用情况。',
    DOCK_SEARCH:'无法确认附近的音箱。请开启 Windows 蓝牙，或在系统蓝牙设置中配对。',
    DOCK_OFFER:'候选设备已变化或超时，请重新查找并核对尾号。',
    DOCK_RECORDED:'系统里有同尾号的桌搭。请先查找已配对桌搭。',
    DOCK_PAIR_REJECTED:'Windows 未批准或未能完成配对。请在蓝牙设置检查设备，不要重复添加。',
    DOCK_PAIR_UNCERTAIN:'未能确认配对结果。请先查找已配对桌搭，再检查系统默认音频，避免重复配对。',
    DOCK_SCAN:'未能读取桌搭列表。请检查 Windows 蓝牙是否已开启。',
    DOCK_CHANGED:'当前设备与原配对记录不符，或音频设备不完整。请在设备连接页重新查找并核对。',
    SETTINGS_UNAVAILABLE:'无法确认麦克风设置，已暂停待机。请停止待机，在「按键与唤醒」核对并重新保存设置。',
    DOCK_INCOMPLETE:'这台桌搭缺少麦克风或扬声器。请检查 Windows 是否已完成音频配对。',
    DOCK_AMBIGUOUS:'有多台桌搭使用相同的蓝牙名称，暂时无法区分。',
    DEFAULT_CHANGED:'回连时 Windows 切换了默认音频，请检查当前声音设置。',
    DOCK_OFFLINE:'桌搭的麦克风或扬声器离线。请确保底座开机且手机未占用音频。',
    MIC_ERROR:'桌搭麦克风不可用，请检查麦克风权限和连接。',MIC_TIMEOUT:'桌搭没有及时返回声音，请检查连接。',
    MIC_BUSY:'桌搭麦克风正在使用中。',AUDIO_BUSY:'桌搭扬声器正在使用中。',
    OTHER_INPUT:'通话客户端正在使用其他麦克风。',OTHER_OUTPUT:'通话客户端正在使用其他播放设备。',LOCKED:'电脑已锁屏，测试已结束。',
    NO_METER:'暂时无法确认音频来自桌搭。',CHECK_DEFAULT_OUTPUT:'请先将默认播放切回原来的音箱或显示器。',
    PAIRING_REQUIRED:'请先在 Windows 蓝牙设置中完成手环配对。',SELECT_DEVICE:'请选定一只手环。',
    DEVICE_NOT_FOUND:'没有找到这只手环，请重新检测。',DEVICE_BUSY:'系统报告手环已有连接。先核对蓝牙验证记录及原连接状态，暂时不要反复配对。',
    PHONE_UNKNOWN:'无法确定目标手机。请检查蓝牙配对和名称，重新查找后再选择。',
    BAND_PACKAGE:'保存或校验未成功。请选择本机普通目录下的新 RPK 文件。未通过校验的文件请勿安装。',
    PHONE_PACKAGE:'保存或校验未成功。请选择本机普通目录下的新 APK 文件，不会覆盖已有文件。未通过校验的文件请勿安装。',
    LOCAL_STORAGE:'找不到 Windows 本地应用数据目录。请检查当前账号的 LOCALAPPDATA 设置。',
    PHONE_CONNECT:'连不上手机。请在手机的星眸互联中选定这台电脑，重新开始等待后再试。',
    PHONE_OBSERVE:'手机未确认等候模式。请更新星眸互联。未尝试自动重开。',
    PHONE_HANDSHAKE:'手机未确认本次联动。请在星眸互联中核对电脑和手环，重新开始等待。',
    PHONE_CLOSED:'手机中转已结束。请确认星眸互联仍在运行，手环与小米运动健康保持连接。',
    PHONE_FRAME:'手机返回了不兼容的数据，请核对星眸互联和桌宠的版本。',
    NO_APP_RECEIPT:'暂时没有收到手环回执。请确认已安装同签名的星眸桌宠，并保持应用在前台。',
    RECOVERY_FAILED:'页面隐藏后未能确认新动画帧，已停止自动恢复。请检查手环上的星眸桌宠。',
    DISCONNECTED:'手环已断开，请靠近电脑后重新检测。',RADIO_UNAVAILABLE:'无法读取蓝牙状态，请检查 Windows 蓝牙。',
    AUTH_FAILED:'授权验证失败，请检查目标设备和所用授权。',ALREADY_INSTALLED:'设备上已有星眸桌宠，未覆盖安装。',
    KEEP_PREVIEW:'此版本需保留自定义图片功能，请使用兼容的桌宠包。',NO_UPGRADE:'手环版本不低于所选版本，未修改应用。',UNKNOWN_VERSION:'未读到已安装版本，无法安全升级。',
    THEME_SIZE:'同步要求每帧最多 28 KiB，48 帧合计最多 1 MiB。电脑预览仍可用。',
    THEME_NOT_READY:'请直连支持图片缓存的手环桌宠，等待新的回执。',THEME_CHANGED:'表情包有变化，请重新打开表情库。',
    THEME_INVALID:'无法校验所选的自定义表情包。',
    RECEIPT_LOST:'手环回执已中断，联动已停止。请检查蓝牙连接与桌宠前台状态。',
    NO_RECEIPT:'没有收到桌宠回执。请检查手环上的桌宠是否在前台。',
    LINK_FAILED:'无法建立联动。请检查手环固件、授权和蓝牙通道。',
    BAND_DIAL_FAILED:'暂时无法连接手环。请确认蓝牙已开启，手环在电脑附近，再重试联动。',
    BAND_DIAL_TIMEOUT:'等待蓝牙连接超时。可直接重试联动，手环若弹出确认，请在手环上同意。',
    OTHER_MANAGER:'另一款手环管理软件正在运行。退出它后再试，无需解绑。',
    TRANSPORT_ERROR:'手环蓝牙通信中断。请检查蓝牙和距离，保留原配对，重新核对手环版本。',
    UPLOAD_PREP_TIMEOUT:'等待手环接收安装包超时，尚未发送应用内容。请确认手环可用。',
    UPLOAD_PREP_ERROR:'手环在准备接收安装包时断开。请保持靠近电脑，再核对版本。',
    UPDATE_TARGET_CHANGED:'联动状态或所选手环已变化，本次升级未开始。请等待新回执后核对设备。',
    UPDATE_RECEIPT_TIMEOUT:'还没收到这只手环的新回执，升级未开始。原联动已保留，收到回执后可重试。',
    UPDATE_RELEASE_TIMEOUT:'蓝牙通道仍在使用中，升级未开始。请等待系统刷新，保留原有配对。',
    FACE_NOT_CONFIRMED:'手环没有回传所选状态。请确认桌宠已打开。',INVALID_FACE:'当前桌宠无法识别该表情状态。',
    NOT_INSTALLED:'手环尚未安装星眸桌宠。',NO_LINK:'请先开始手环联动。',LINK_ACTIVE:'请先结束当前联动。',
    LINK_OFFLINE:'联动已断开，请重新开始联动。',LINK_BUSY:'手环联动通道正在使用。',BUSY:'上一项操作尚未完成。',
    ACK_TIMEOUT:'未能及时收到手环回执。请确认星眸桌宠位于前台。',LINK_TIMEOUT:'手环连接超时。请检查手环蓝牙和桌宠状态。',
    INSTALL_REFUSED:'手环未接受安装请求，原有应用保持不变。',INSTALL_UNVERIFIED:'未能确认安装结果。请先点「验证并联动」核对实际版本，暂时不要重复升级。',
    UPLOAD_REJECTED:'手环未接受文件，请检查可用空间。',PACKAGE_CHANGED:'安装包与预期不符，请使用随附的原版文件。',
    INVALID_APP_SIGNATURE:'应用签名未通过校验。',PACKAGE_UNAVAILABLE:'桌宠安装包不可用。',LOCAL_FILE_REQUIRED:'只能选择本地文件。',
    NOT_BOUND:'请先在独立窗口绑定 Dot。',STOP_FIRST:'请先在 Dot 通话页停止待机，再继续操作。',MISSING_HOST:'未找到通话组件。',
    STARTUP_FAILED:'登录启动项未能更新。请检查是否有其他版本的星眸设置了登录启动。',
    START_FAILED:'唤醒服务未能启动，请查看维护与诊断。',INVALID_SETTINGS:'请用 2 至 8 个常用汉字，或至少两个音节的中英文短语。生僻英文名可换成常用读法。',
    INVALID_NEAR_WORD:'请用与唤醒词读音不同的中文或英文短语。清空可关闭。',
    INVALID_PACK:'无法导入该表情包。请按创作提示词里的尺寸、文件名与 ZIP 结构检查。',
    INVALID_ID:'找不到所选的表情包。',INVALID_STATE:'表情状态不可用。',IO_ERROR:'暂时无法读写本地文件，请检查访问权限。',
    BAD_REPLY:'桌面程序返回的数据不完整。',UNKNOWN_ACTION:'此版本尚不支持该操作。'
  };
  let serial = 0, page = 'overview', snapshot = null, selected = '', dirty = false, busy = false;
  let lastPrefs = null, refreshing = null, refreshQueued = false, noticeTimer, updateSequence = 0;
  let testingWord=false,wordFeedback='',wordAccepted=false;
  let testingKey=false,keyCancelled=false,keyFeedback=null;
  let sweepTimer,smileTimer,sweepRequestedUntil=0;
  const checked = new Map();
  // A transfer, a package-list check and a live receipt are distinct events.
  // Keep guidance across navigation, without storing a device id on disk.
  let petGuide=null;
  function petAfterTransfer(id,target,kind){
    petGuide={id,target,kind};
    paintPetGuide(getBand(),linkInfo());
  }
  function paintPetGuide(b,link){
    const guide=petGuide,box=$('open-pet');
    if(!guide){box.hidden=true;return;}
    const match=b.dev?.device_id===guide.id;
    if((selected && selected!==guide.id) || (match && link.confirmed && link.current.route==='direct' &&
       b.dev.live_session===true && link.current.reported_face &&
       (link.current.version===guide.target || (guide.kind==='verified' && link.current.verifiedInstall===guide.target)))){
      box.hidden=true;petGuide=null;return;
    }
    box.hidden=!$('install-meter').hidden;
    const uncertain=guide.kind==='unknown';
    const join=match && !uncertain && !busy && !link.active && !b.error && (!b.dev.connected || canResume(b)) &&
      !b.dev.pending && (b.installed || canQuickLink(b,link));
    $('open-pet-link').hidden=!join;
    $('open-pet-link').disabled=!join;
    put('open-pet-title',uncertain?'请先检查手环应用列表':'请在手环上打开「星眸桌宠」');
    let intro=uncertain?'安装结果待核对。':guide.kind==='listed'?'已在列表中找到桌宠，版本待确认。':'手环已确认 '+petName(guide.target)+'。';
    const extra=uncertain?'如果列表里已有桌宠，先点开再核对版本，勿重复安装。':
      '若已回到应用列表，请手动打开。'+
      (link.active?'正在等待手环回执。':
       join?'已看到眼睛时，点「验证并联动」即可。':
       !match?'等待原手环重新出现，无需再次安装。':
       '看到眼睛后保持前台，等待蓝牙通道就绪。');
    put('open-pet-help',intro+extra);
  }
  $('open-pet-dismiss').addEventListener('click',()=>{petGuide=null;$('open-pet').hidden=true;});
  command('open-pet-link',async()=>{
    if(!petGuide || petGuide.id!==selected || petGuide.kind==='unknown')return;
    await startDirect(canQuickLink(getBand(),linkInfo()));
  });
  const scanChanges=new Map();
  let scanExpiry=0, lastTarget='', emptyScan=false;
  let pairedDocks=[], dockScanned=false;
  let phoneIds=[], phonesListed=false;
  const hasBridge=()=>snapshot?.desktopOnly===false;
  const canLinkPhone=()=>hasBridge() && phoneIds.includes($('phone-choice').value);
  const isSuffix=value=>typeof value==='string' && /^[0-9A-F]{4}$/.test(value);
  const dockText={online:'在线',offline:'已配对，离线',duplicate:'尾号重复',incomplete:'音频不完整'};
  const canSelectDock=()=>pairedDocks.some(x=>x.suffix===$('dock-choice').value && ['online','offline'].includes(x.state));
  const linkStates={STARTING:'正在连接',LINKED:'通道已连接',SENT:'已发出指令',ACK:'收到回执',RECOVERING:'正在恢复',OFF:'未联动',ERROR:'联动中断'};
  function linkInfo() {
    const raw=snapshot?.band?.link || {};
    // Older helpers reported wire 10 for unrecognised app builds. Only
    // reconcile an install receipt from this device and this window.
    const same=raw.route==='direct' && raw.version===10 && raw.version_source!=='legacy' &&
      snapshot?.band?.devices?.find(d=>d.live_session===true && d.device_id===selected);
    const installed=same && checked.get(same.device_id);
    const legacy=same && installed?.authenticated && installed.installed && fullGallery(installed.version);
    const current=legacy?{...raw,version:null,verifiedInstall:installed.version}:raw, state=current.state;
    const active=current.running===true;
    const away=active && ['hide','exit','gap'].includes(current.last_event);
    const canSend=active && !away && ['LINKED','SENT','ACK'].includes(state);
    const ack=Number.isSafeInteger(current.ack) && current.ack>0;
    const confirmed=active && !away && state==='ACK' && ack && current.fresh===true;
    const recovering=active && state==='RECOVERING';
    const error=state==='ERROR';
    let title='未联动';
    if(!snapshot)title='未检测';
    else if(error)title=linkStates.ERROR;
    else if(recovering)title=current.observe_only===true?'等待手环返回':linkStates.RECOVERING;
    else if(away)title=({hide:'桌宠已隐藏',exit:'桌宠已退出',gap:'回执出现间断'})[current.last_event];
    else if(active)title=state==='ACK' && !confirmed?'等待新回执':linkStates[state] || '连接中';
    const problem=error || recovering || away;
    return {current,active,canSend,ack,confirmed,recovering,error,away,problem,title,phone:current.route==='phone'};
  }
  function returnMode(link) {
    const field=$('observe-return');
    if(link.active)field.checked=link.current.observe_only===true;
    put('observe-note',field.checked?
      '最多等 90 秒，手环自行显示后再同步。'+(hasBridge()?'手机中转从星眸互联 0.4 起支持。':''):
      '关闭时，意外隐藏 15 秒后可尝试重开。要退出，请按住眼睛约 1.5 秒再松手。');
  }
  function returnOptions() {
    return $('observe-return').checked?{observe_only:true}:{};
  }
  function bandAlert(link) {
    if(!link.recovering && !link.away)return null;
    if(link.recovering && link.current.observe_only===true)
      return ['手环联动','等待手环返回','最多等待 90 秒，期间不发送表情。收到新的保亮回执并确认帧增长后继续。','查看联动','devices','warn'];
    const note=link.recovering?'桌宠已进入后台，正在尝试重新打开，请等待新回执。':
      link.current.last_event==='hide'?'手环已把桌宠切到后台。请等候新回执，若未恢复，可在手环上重新打开星眸桌宠。':
      link.current.last_event==='exit'?'手环已退出桌宠。需要继续时，请重新打开星眸桌宠并检查联动。':
      '手环回执出现间断。正在等待新回执，暂时无法确认保亮和动画状态。';
    return ['手环联动',link.recovering?'正在恢复桌宠':link.title,note,'查看联动','devices','warn'];
  }
  function bandVersion(n){return Number.isSafeInteger(n) && n>0?n:null;}
  const clean = (s,n=72) => typeof s==='string' ? s.replace(/[\u0000-\u001f\u202a-\u202e\u2066-\u2069]/g,' ').trim().slice(0,n) : '';
  const fmt = value => validWord(value) ? (/[a-z]/i.test(value)?value:(value.length>2 && value.startsWith('你好')) || value.length===4 ? value.slice(0,2)+'，'+value.slice(2) : value) : '—';
  function badge(id,text,tone='') { put(id,text); $(id).dataset.tone=tone; }
  let busyBandId='';
  function notice(message, warn=false, transient=false) {
    clearTimeout(noticeTimer);
    busyBandId='';
    $('notice').hidden=!message;
    badge('notice', message, warn ? 'warn':'');
    if (message && (!warn || transient)) noticeTimer=setTimeout(()=>{busyBandId='';$('notice').hidden=true;},4800);
  }
  function failure(error) {
    const code = error?.message;
    if(code==='BUSY'){
      if(error.linkTarget){
        notice('正在处理手环连接，请留意手环上的确认提示。',false,true);
        busyBandId=error.linkTarget;
      }else notice(errors.BUSY,true,true);
      return;
    }
    if(code==='UPDATE_RECEIPT_TIMEOUT' || code==='UPDATE_TARGET_CHANGED'){
      notice(errors[code],true,true);
      return;
    }
    const simple = typeof code==='string' && /^[A-Z_]{2,60}$/.test(code);
    notice(simple && Object.hasOwn(errors,code) ? errors[code] : '这次操作未完成。'+(simple?'（'+code+'）':''), code!=='CANCELLED');
  }
  function bandReminder(){
    const el=$('band-confirm'),link=linkInfo(),d=link.current;
    // This is a prompt to look at the band, not a claim that its OS has
    // displayed a dialog. The app has no such telemetry.
    const local=[...pending.values()].some(q=>q.look);
    const automatic=snapshot?.band?.resume?.connecting===true && !link.active;
    const opening=link.active && d.route==='direct' && d.state==='STARTING';
    const receipt=link.active && d.route==='direct' && !link.ack && ['LINKED','SENT'].includes(d.state);
    const visible=(local || automatic || opening || receipt) && $('install-meter').hidden;
    el.hidden=!visible;
    if(!visible){delete el.dataset.phase;return;}
    const phase=receipt?'receipt':'bluetooth';
    if(el.dataset.phase===phase)return;
    el.dataset.phase=phase;
    put('band-confirm-title',receipt?'正在等待桌宠回执':'请看手环，确认连接');
    put('band-confirm-note',receipt?'已请求打开桌宠。如果手环停在应用列表，请点开「星眸桌宠」。':
      '如果手环弹出连接请求，请点 ✓ 同意。没有提示时，等待连接即可。');
  }
  let initialPanelShown=false;
  host?.addEventListener('message', event=>{
    const msg=event.data;
    if(msg?.event==='showBandSettings'){
      if(initialPanelShown || dirty || busy || page!=='overview' || Object.keys(msg).length!==1)return;
      initialPanelShown=true;
      show('devices');
      jumpToSection('direct-settings');
      return;
    }
    if(msg?.event==='voiceChanged' || msg?.event==='bandChanged'){
      // No state or instruction from the event is accepted. A normal status
      // request also rechecks both endpoints and the current Dot attempt.
      if(autoRefresh() && !busy) requestLatest();
      return;
    }
    if(msg?.event==='desktopUpdate'){
      if(desktopJob && pending.get(msg.id)?.desktop===desktopJob)desktopProgress(msg);
      return;
    }
    if(msg?.event==='upload'){
      const upload=pending.get(msg.id)?.upload;
      if(!upload || !Number.isInteger(msg.sent) || !Number.isInteger(msg.total) ||
         msg.total<=0 || msg.total>2200 || msg.sent<0 || msg.sent>msg.total ||
         msg.sent<=upload.sent || (upload.total && upload.total!==msg.total))return;
      upload.sent=msg.sent;upload.total=msg.total;
      if(msg.sent<msg.total)put('install-next','请保持手环和电脑连接。传输期间关闭窗口会先最小化。');
      if(msg.sent===msg.total){
        $('install-next').dataset.sent='true';
        put('install-next','请看手环。如果出现连接提示，请点 ✓ 同意。若已返回应用列表，请点开「星眸桌宠」，无需重复安装。');
      }
      $('install-progress').max=msg.total;
      $('install-progress').value=msg.sent;
      put('install-upload',msg.sent===msg.total?'文件已发送，正在核对手环应用列表…':
        '已发送 '+msg.sent+' / '+msg.total+' 包 · '+Math.floor(100*msg.sent/msg.total)+'%');
      return;
    }
    if(msg?.event==='keyReady'){showKeyReady();return;}
    if(testingWord && msg?.event==='wordReady'){
      put('word-result','现在请对桌搭说「'+fmt(testingWord)+'」。10 秒内会自动结束。');return;
    }
    if (!msg || typeof msg!=='object' || !pending.has(msg.id)) return;
    const p=pending.get(msg.id); pending.delete(msg.id); clearTimeout(p.timeout);
    if(p.look)bandReminder();
    if (msg.ok===true) p.resolve(msg);
    else p.reject(new Error(typeof msg.error==='string'?msg.error:'BAD_REPLY'));
  });
  function send(action,args={},limit=30000) {
    if (!host) return Promise.reject(new Error('OFFLINE'));
    return new Promise((resolve,reject)=>{
      const id=++serial;
      const look=['linkBand','checkBand','openBand','pairLocalBand','importBand'].includes(action);
      const timeout=setTimeout(()=>{pending.delete(id);if(look)bandReminder();reject(new Error('TIMEOUT'));},limit);
      const upload=['installBand','updateBand'].includes(action)?{sent:-1,total:0}:null;
      if(upload){
        petGuide=null;$('open-pet').hidden=true;
        $('install-next').dataset.sent='false';
        put('install-next','请看手环。若出现连接请求，请点 ✓ 同意。传输期间请保持连接。');
        $('install-progress').max=1;$('install-progress').value=0;
        put('install-upload',args.pause_current?'确认后将自动暂停同步，准备升级…':'正在核对手环和应用版本…');
        $('install-meter').hidden=false;
      }
      pending.set(id,{resolve,reject,timeout,upload,look,desktop:action==='installDesktop'?desktopJob:null});
      if(look || upload)bandReminder();
      try { host.postMessage({id,action,args}); }
      catch { pending.delete(id); clearTimeout(timeout); if(look)bandReminder();reject(new Error('OFFLINE')); }
    });
  }
  function prefs() {
    const config={keyword:compactWord($('keyword').value),key:$('key').value,autostart:$('autostart').checked};
    const near=compactWord($('near-word').value);
    if(near)config.nearWord=near;
    if($('wake-level').value==='strict')config.strictWake=true;
    if($('wake-level').value==='sensitive')config.sensitiveWake=true;
    if($('quiet-standby').checked)config.quietStandby=true;
    if($('key-tone').checked===false)config.muteKeyTone=true;
    if($('long-reply-wait').checked===true)config.longReplyWait=true;
    if($('auto-reconnect').checked)config.reconnect=true;
    if($('follow-work').checked)config.workEvents=true;
    return config;
  }
  function setPrefs(s) {
    $('keyword').value=s.keyword; $('key').value=s.key; $('autostart').checked=s.autostart===true;
    $('near-word').value=s.nearWord || '';
    $('wake-level').value=s.strictWake===true?'strict':s.sensitiveWake===true?'sensitive':'normal';
    $('quiet-standby').checked=s.quietStandby===true;
    $('key-tone').checked=s.muteKeyTone!==true;
    $('long-reply-wait').checked=s.longReplyWait===true;
    $('auto-reconnect').checked=s.reconnect===true;
    $('follow-work').checked=s.workEvents===true;
    dirty=false;
  }
  function getBand() {
    const b=snapshot?.band || {};
    const devices = Array.isArray(b.devices) ? b.devices.filter(d=>d && typeof d.device_id==='string' && d.device_id) : [];
    const left=scanExpiry-Date.now();
    if(!snapshot || b.error || left<=0 || left>90000){
      scanChanges.clear();
      emptyScan=false;
    }
    if(devices.length || b.link?.running)emptyScan=false;
    for(const key of scanChanges.keys())if(!devices.some(d=>d.device_id===key))scanChanges.delete(key);
    if(!devices.some(d=>d.device_id===selected)){
      const only=devices.length===1?devices[0].device_id:'';
      selected=only && (!lastTarget || lastTarget===only)?only:'';
    }
    if(selected)lastTarget=selected;
    const dev=devices.find(d=>d.device_id===selected);
    const change=scanChanges.get(selected);
    const record=dev?.saved_only?'本机记录':change==='new'?'本轮新增':change==='updated'?'记录已更新':'系统记录';
    const prev=checked.get(selected);
    // A global running session need not belong to the one visible cache row.
    const linked=linkInfo();
    const current=dev?.live_session===true && b.link?.route==='direct' && linked.confirmed &&
      !!b.link.reported_face && bandVersion(linked.current.version)!==null;
    const auth=current || (!!dev && !(b.link?.route==='phone' && b.link.running) && prev?.authenticated===true);
    const installed=current || (auth && prev?.installed===true);
    const version=current?b.link.version:installed?bandVersion(prev.version):null;
    return {dev,devices,auth,installed,current,version,record,change,paired:dev?.paired===true,error:b.error};
  }
  function emptyBandView(){
    if(emptyScan)return ['本轮未找到','经典蓝牙未列出手环，可检查广播','经典蓝牙没有列出手环。可点「检查手环广播」，无需解绑或重置。'];
    if(lastTarget)return ['未发现','手环记录已消失，可重新查找','Windows 暂未列出先前选择的手环。请重新查找并核对目标。'];
    return ['待查找','手环需单独连接，点这里查找','音箱可用时，仍需单独连接手环。点「查找手环」查看经典蓝牙记录。'];
  }
  function canResume(b){
    return snapshot?.desktopOnly===true && !b.error && b.dev?.saved===true &&
      !b.dev.pending && !(b.auth && !b.installed);
  }
  function resumePanel(b,link,locked){
    const resume=snapshot?.band?.resume;
    const allowed=canResume(b);
    const automatic=allowed && resume?.eligible===true &&
      b.devices.filter(x=>x.saved===true || x.pending===true).length===1;
    const retry=allowed && !link.active && b.devices.filter(x=>x.saved===true || x.pending===true).length===1;
    const starting=resume?.connecting===true && !link.active;
    const label=starting?'正在联动':link.error?'重试联动':'立即联动';
    const paused=resume?.paused===true;
    $('home-band').classList.toggle('has-resume',retry);
    $('home-resume').hidden=!retry;
    $('home-resume').disabled=!retry || locked || starting;
    put('home-resume-label',label);
    put('link-band-label',allowed?label:'开始联动');
    $('auto-band-row').hidden=!automatic;
    $('auto-band').disabled=!automatic || locked;
    $('auto-band').checked=automatic && resume.enabled===true;
    put('auto-band-note',!automatic?'':!resume.enabled?'已关闭。仍可直接联动，不影响当前连接。':
      paused?'自动联动已暂停。点「'+label+'」即可恢复。':
      resume.waiting?'手环暂未就绪，稍后会自动重试。也可以直接点「重试联动」。':
      '启动星眸或意外断开后自动连接。主动结束联动后暂停。');
    const prev=link.current.previous_end;
    const reasons={exit:'桌宠主动退出',hide:'桌宠转入后台',cooldown:'短时间内多次隐藏',stale:'回执过期',
      hidden_again:'重开后再次隐藏',no_new_frames:'重开后动画未恢复',not_returned:'等待返回超时',
      lost_process:'连接进程停止',RECEIPT_LOST:'手环回执中断',RECOVERY_FAILED:'桌宠恢复失败',
      TRANSPORT_ERROR:'蓝牙通信中断',LINK_TIMEOUT:'通信超时',LINK_OFFLINE:'联动断开',DISCONNECTED:'手环断开',
      DEVICE_REJECTED:'手环拒绝请求',LINK_FAILED:'连接异常',LINK_PROTOCOL:'通信异常',TIMEOUT:'等待超时'};
    const show=!link.active && prev && Object.hasOwn(reasons,prev.reason) && Number.isSafeInteger(prev.at) &&
       prev.at>0 && prev.at<=Date.now()/1000+2 && Number.isSafeInteger(prev.ack) && prev.ack>0;
    $('previous-end').hidden=!show;
    put('previous-end',show?'上次联动于 '+new Date(prev.at*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false})+
      ' 结束 · '+reasons[prev.reason]+' · 收到 '+integer(prev.ack)+' 条回执':'');
  }
  function canQuickLink(b,link){
    return snapshot?.desktopOnly===true && !link.active && !!b.dev && !b.error &&
      (!b.dev.connected || canResume(b)) && !b.dev.pending && !(b.auth && !b.installed) &&
      snapshot?.band?.resume?.connecting!==true;
  }
  function canPauseUpdate(b,link){
    const c=link.current, v=bandVersion(c.version);
    return snapshot?.desktopOnly===true && b.dev?.saved===true && !b.dev.pending && !b.error &&
      b.dev.live_update===true && link.confirmed && c.route==='direct' && v && v<regularBuild &&
      c.sweep?.stage!=='active' && !['syncing','confirming'].includes(c.sync) &&
      !inCallPhase(snapshot?.voice?.state);
  }
  function canQuickUpgrade(b,link){
    if(link.active)return !!canPauseUpdate(b,link);
    return canQuickLink(b,link) && !b.dev.connected && b.dev.saved===true && (!b.auth ||
      (b.installed && b.version!==null && b.version<regularBuild));
  }
  function stableUpgrade(b,link){
    if(canQuickUpgrade(b,link))return true;
    return !link.active && !!b.dev && !b.error && !b.dev.connected && !b.dev.pending &&
      b.installed && b.version!==null && b.version<regularBuild;
  }
  function showBuilds(b,link){
    const current=link.current;
    const received=bandVersion(current.version);
    const live=link.confirmed && received!==null;
    const checkedNow=!link.active && b.auth;
    const history=!live && !checkedNow && link.ack && !!received;
    const v=live||history?received:checkedNow?b.version:null;
    const pc='电脑端 '+(clean(snapshot?.appVersion,24)||'—');
    const text=link.confirmed && current.verifiedInstall?'已安装 '+petName(current.verifiedInstall):
      history?'上次联动 '+petName(v):live?'运行中 '+petName(v):v?'已确认 '+petName(v):
      checkedNow && !b.installed?'未安装':'版本待确认';
    for(const id of ['home-build','band-build'])put(id,pc);
    for(const id of ['home-pet-version','band-pet-version','pc-installed']){
      put(id,id==='home-pet-version'?'桌宠 · '+text:text);
      $(id).dataset.tone=history?'history':v && v<regularBuild?'older':v?'current':'';
    }
    const stamp=current.version_at, dated=Number.isSafeInteger(stamp) && stamp>0 && stamp<=Date.now()/1000+2;
    const at=dated?new Date(stamp*1000).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}):'';
    const note=history?'上次联动'+(at?'于 '+at:'')+'，当前版本待核对。':'';
    const msg=link.phone && link.active?'手机中转期间无法在电脑升级。':
      link.active && inCallPhase(snapshot?.voice?.state)?'请等待 Dot 通话结束后升级。':
      link.active && current.sweep?.stage==='active'?'正在轮测表情，完成后即可升级。':
      link.confirmed && current.verifiedInstall?'已收到联动回执，当前运行版本待确认。':
      link.active && !live?'等待新的桌宠版本回执。':
      (live||checkedNow) && v>=regularBuild?'已确认 '+petName(v)+'，无需升级。':
      canPauseUpdate(b,link)?'升级时会自动暂停表情同步，完成后恢复联动。':
      link.active?'无法确认当前联动与所选手环一致。请先核对设备，必要时结束联动。':
      b.error?'暂时无法获取蓝牙状态。':!b.dev?'请先选择手环。':
      b.dev.pending?'请先完成本机授权验证。':
      b.dev.connected && canResume(b)?'先恢复联动，即可核对手环上的桌宠版本。':
      b.dev.connected?'Windows 显示已有连接，请先核对当前管理端。':
      checkedNow && !b.installed?'尚未安装，请先安装星眸桌宠。':
      stableUpgrade(b,link)?(v?'当前为 '+petName(v)+'。':'')+'升级后可使用八套内置表情、同步自定义图片，并自动恢复联动。':
      '验证后可检查手环上已安装的星眸桌宠。';
    const motion=!history && v===16?'0.3.0 是手环端的桌宠版本。升级至 V1 可开启动作互动。':
      !history && (v===17 || v===18)?'升级到 '+petName(regularBuild)+' 后，摇晃时会播放「完成」笑脸。':'';
    put('version-note',note+motion+msg);
    put('upgrade-guide',note+motion+msg);
  }
  function canEnroll(b,link){
    const d=b.dev;
    return snapshot?.desktopOnly===true && !b.error && !b.auth && !link.active &&
      !!d && d.saved===false && d.remembered===false && d.paired===false && d.connected===false &&
      !d.pending && !d.saved_only && !d.protected_device && ['new','updated'].includes(b.change);
  }
  function directPanel(b,link){
    const mobile=hasBridge();
    for(const id of ['phone-bridge','phone-from-direct','phone-from-auth','mobile-auth-help','guide-phone','guide-mobile-copy']){
      $(id).hidden=!mobile;
    }
    if(!mobile){
      $('phone-bridge').open=false;
      if(phonesListed || phoneIds.length)clearPhones();
    }
    $('guide-pc-copy').hidden=mobile;
    $('pc-check').hidden=$('pc-auth-help').hidden=snapshot?.desktopOnly!==true;
    if($('pc-check').hidden)return;
    const known=b.dev && !b.error, saved=known && b.dev.saved===true;
    const direct=link.active && link.current.route==='direct';
    const pair=direct?(link.confirmed?'已直连':link.problem?'等待恢复':'正在直连'):b.error?'读取失败':!b.dev?b.devices.length?'待选择':emptyBandView()[0]:
       b.dev.connected?'系统已连接':b.dev.saved_only?'未列出':b.paired?'已配对':'未配对';
    const grant=!known?'待选择':b.dev.pending?'待核验':b.auth?'已验证':saved?(direct?'已保存':'已存，待验证'):'未保存';
    const receipt=link.active?(link.phone?'其他通道':link.problem?link.title:link.confirmed?'已回应':'等待回执'):
        link.error?'联动中断':'未联动';
    for(const [id,value,tone] of [['pc-pair',pair,direct?(link.confirmed?'ok':link.problem?'warn':''):b.error?'warn':b.paired?'ok':''],
      ['pc-grant',grant,known && b.auth?'ok':known && !saved?'warn':''],
      ['pc-receipt',receipt,link.problem?'warn':link.confirmed && !link.phone?'ok':'']]){
      put(id,value);$(id).dataset.tone=tone;
    }
    const next=link.active?link.phone?'已有中转会话。结束联动后再直连。':
      link.problem?'请查看上方的联动记录。窗口不会重复发起连接。':
      link.confirmed?'桌宠已回传运行状态。屏幕是否点亮仍需查看手环。':
      '等待桌宠回传运行状态。无需再次连接。':
      b.error?'Windows 暂时无法读取蓝牙设备。请检查蓝牙适配器。':
      !b.dev?b.devices.length?'请选择自己的手环，再核对设备授权。':'可先查找手环，也可从原小米账号导入授权。请保留原绑定。':
      canResume(b)?(b.dev.connected?'蓝牙已连接，桌宠尚未联动。':'本机已保存授权。')+'点「验证并联动」直接连接，无需重复确认。':
      b.dev.connected?'Windows 显示已有连接。请先核对占用情况，保留原绑定。':
      b.dev.pending?'手环可能已绑定。请先在第 2 步点「验证连接」。无需重新绑定。':
      b.auth && !b.installed?'已验证手环，尚未发现桌宠。可在第 3 步单独确认安装。':
      b.installed?'已确认桌宠。点「验证并联动」请求打开应用，等待运行回执。':
      saved?'本机已保存授权。已装桌宠可点「验证并联动」。首次安装请先在第 2 步验证连接。':
      '本机未保存授权。可用原小米账号导入，也可用这只手环的分享码或授权码。';
    put('pair-local-hint',link.active?'已有联动。无需再次绑定。':
      b.dev && (b.dev.connected || b.paired || b.dev.remembered || b.dev.protected_device || saved || b.dev.pending || b.auth)?'已有连接或本机记录。请使用原有授权。':
      canEnroll(b,link)?'仍需在电脑上单独确认。只核对自己的手环，出现清空提示请取消。':'仅限刚查找到的全新设备，不可用于切换连接。');
    if($('pc-next').textContent!==next)put('pc-next',next);
  }
  const stockNames={"orbit-v8":"星眸","amber-cat":"橘灯猫","tidal-byte":"潮汐像素","sprout-glow":"萤芽","neon-fault":"霓虹故障","code-rain":"数字雨","luma-pupil":"星糖大眼","prompt-cursor":"终端光标"};
  const needsExtendedPack=id=>Object.hasOwn(stockNames,id) && !['orbit-v8','amber-cat','tidal-byte'].includes(id);
  function currentPack(link){
    const p=link.current.active_pack;
    if(!link.confirmed || link.current.version===8 || (needsExtendedPack(p) && !fullGallery(link.current.version)) || Date.now()-statusReadAt>=15000)return '';
    return typeof p==='string' && (Object.hasOwn(stockNames,p) ||
      (p==='custom' && cacheBuild(link.current.version)))?p:'';
  }
  function confirmedCustom(link){
    const c=link.current;
    if(currentPack(link)!=='custom' || c.route!=='direct' || c.sync!=='applied' ||
       c.completed!==48 || c.light!=='held' || c.assets!==true || !/^[a-f0-9]{64}$/.test(c.custom_sha256||''))return null;
    return face.packs.find(p=>p.builtin===false && p.sha256===c.custom_sha256) || null;
  }
  function packFeedback(link){
    const v=link.current.version,legacy=link.active && v===8;
    const actual=currentPack(link);
    const known=Object.hasOwn(stockNames,face.selected);
    const target=known?stockNames[face.selected]:'';
    const applied=confirmedCustom(link);
    const label=actual==='custom'?(clean(applied?.name||'',50)||'自定义表情'):stockNames[actual];
    const limited=link.active && Number.isInteger(v) && !fullGallery(v);
    const newer=limited && needsExtendedPack(face.selected);
    $('pack-upgrade').hidden=link.phone || !limited;
    const same=actual && (known?actual===face.selected:!!applied && applied.id===face.selected);
    if(!link.active || same || legacy || !known)face.pending=null;
    const delayed=face.pending?.id===face.selected && Date.now()-face.pending.at>=12000;
    const message=legacy?'当前桌宠只有一套表情，升级后可切换八套内置表情。':
      newer?'「'+target+'」正在电脑预览。当前桌宠没有这套表情，请先升级。':
      !link.active?'当前仅在电脑预览。联动后将同步已选的内置套装。':
      !link.confirmed?'等待手环回执，暂时无法确认套装。':
      same?'手环已确认 · '+label+' · '+petName(v)+(limited && actual!=='orbit-v8'?' · 旧版图案，升级可去掉外框':''):
      known && delayed?'暂未确认「'+target+'」'+(label?'，手环仍回报「'+label+'」。':'。')+'请检查联动。':
      known?'等待手环确认「'+target+'」'+(label?' · 当前为'+label:''):
      label?'手环最近回报 · '+label+' · '+petName(v):'等待手环回报套装。';
    put('pack-receipt',message);
    $('pack-receipt').dataset.tone=legacy || newer || (known && delayed && !same)?'warn':same?'ok':'';
    for(const b of $('packs').children){
      const mark=b.lastElementChild || b.children[b.children.length-1];
      if(!mark || !mark.dataset.packId)continue;
      const id=mark.dataset.packId;
      const isWatch=(actual===id && Object.hasOwn(stockNames,id)) || applied?.id===id;
      const isPc=face.selected===id;
      mark.hidden=!isWatch && !isPc;
      mark.textContent=isWatch?(isPc?'已同步':'手环'):'电脑';
      mark.dataset.tone=isWatch || isPc?'ok':'';
    }
  }
  function updateSync(link,locked){
    const current=link.current,stage=current.sync;
    const transfer=link.active && ['syncing','confirming'].includes(stage);
    const pack=face.packs.find(p=>p.id===face.id);
    const custom=pack?.builtin===false;
    const capable=current.route==='direct' && link.confirmed && cacheBuild(current.version) && current.assets===true;
    const n=Number.isSafeInteger(current.completed) && current.completed>=0 && current.completed<=48 ? current.completed:0;
    const reused=Number.isSafeInteger(current.cached) && current.cached>0 && current.cached<=n ?
      '，复用 '+current.cached+' 帧':'';
    const errors={
      unknown:'未收到完整的切换回执，结果未确认。请检查手环后再决定是否重试。',
      display:'图片显示失败，手环已离开刚才的套装。可选择内置表情。',
      unsupported:'手环未提供文件接口。',verify:current.completed===0 && cacheBuild(current.version) && current.version<15 ?
        '图片校验失败。请先使用内置表情，升级桌宠后再试。':
        '手环回读校验失败。请先用内置表情，检查手环缓存及表情包。',changed:'表情包有变化，请重新进入表情库。',
      hidden:'手环已离开桌宠页面，同步停止。',size:'单帧需在 28 KiB 内，整套在 1 MiB 内。',
      io:'手环缓存写入失败，请检查剩余空间。',selection:'手环已回报新图片，未能保存电脑端的选择。',
      timeout:'等待手环回执超时。',disconnected:'蓝牙连接已断开，请重新连接。'
    };
    const allowed=custom && pack.watch_ready===true && /^[a-f0-9]{64}$/.test(pack.sha256||'');
    $('pack-sync').hidden=!custom && !transfer && stage!=='failed';
    $('send-pack').disabled=locked || !allowed || !capable || transfer || current.sweep?.stage==='active';
    $('send-pack').hidden=transfer;
    $('cancel-pack').hidden=!transfer || stage==='confirming';
    $('cancel-pack').disabled=locked || !transfer;
    $('pack-progress').hidden=!transfer;
    $('pack-progress').value=n;
    const testing=link.active && current.sweep?.stage==='active';
    const block=locked || transfer;
    for(const b of $('packs').children)b.disabled=block;
    $('choose').disabled=block || !face.id || face.selected===face.id;
    $('choose').hidden=!custom;
    $('pack-tip').hidden=custom;
    put('pack-tip',transfer?'正在同步图片':testing?'点选表情即可停止轮测':link.active && current.version===8?'点选切换电脑预览':'点选内置套装即可切换');
    put('choose',face.selected===face.id?'已设为电脑端表情':'仅设为电脑端表情');
    packFeedback(link);
    const description=transfer?(stage==='syncing'?'已回读 '+n+' / 48 帧'+reused+'。请保持桌宠在前台。':'已回读 48 帧'+reused+'。正在确认连续动画和保亮回执。'):
      link.active && link.phone?'手机联动仅支持手环已有的表情。同步自定义图片需要电脑直连支持图片缓存的版本。':
      custom && pack.watch_ready===false?'此套装只能在电脑预览。手环要求单帧不超过 28 KiB，整套不超过 1 MiB。':
      stage==='failed'?(errors[current.sync_error]||'本轮同步没有完成，保留电脑端表情。'):
      stage==='cancelled'?'已停止同步。':
      stage==='applied' && link.active && current.active_pack==='custom'?
        (confirmedCustom(link)?.id===pack?.id && custom?
          '手环已回报这套自定义表情'+reused+'。已收到动画帧和保亮回执，显示效果请以屏幕为准。':
          currentPack(link)==='custom' && current.light==='held' && current.assets===true && n===48 && /^[a-f0-9]{64}$/.test(current.custom_sha256||'')?
          '手环正使用其他自定义表情。这套表情仅在电脑预览。':
          '当前套装未确认，正在等待新回执。'):
      !link.active?'导入后可在电脑预览。连接支持自定义表情的桌宠后就能同步，无需为每套作品更新应用。':
      current.version===8?'当前桌宠只支持原有表情。升级后可同步导入的图片。':
      !cacheBuild(current.version)?'当前版本仅支持内置表情。升级后即可同步新作品，无需反复更新。':
      !current.assets?'手环没有报告可用的文件接口。':!link.confirmed?'正在等待直连回执。':
      '会在手环缓存中校验并保存 48 帧。每帧最多 28 KiB，总计最多 1 MiB。';
    put('pack-sync-text',description);
  }
  // A name as heard on LE is an expiring hint only. Never copy it into a device record.
  let nearbyRun=null,nearbyHint=null,nearbyTimer;
  const nearbyButton=target=>$('nearby-'+target);
  const nearbyBox=target=>$('nearby-'+target+'-result');
  function leaveNearby(){
    if(nearbyRun){
      nearbyRun=null;
      void send('cancelNearby',{}).catch(()=>{});
    }
    nearbyHint=null;
    clearTimeout(nearbyTimer);
    for(const target of ['band','dock']){
      const box=nearbyBox(target);
      box.hidden=true;box.textContent='';
    }
  }
  function allowNearby(){
    const v=snapshot?.voice;
    return !!host && !busy && !document.hidden && page==='devices' && !linkInfo().active &&
      !!v && !v.panel_only && (v.running===false || (v.running===true && v.fresh===true &&
      ['LOCAL_KEYWORD','BUTTON_READY','DOCK_OFFLINE'].includes(v.state)));
  }
  function nearbyControls(){
    const ready=allowNearby();
    const current=nearbyRun || nearbyHint;
    const selected=snapshot?.dock?.suffix;
    if(current){
      const left=current.until-Date.now();
      if(!ready || left<=0 || left>current.life || current.target==='dock' && current.suffix!==selected)
        leaveNearby();
    }
    for(const target of ['band','dock']){
      const button=nearbyButton(target),active=nearbyRun?.target===target;
      button.disabled=!ready || !!nearbyRun && !active || target==='dock' && !isSuffix(selected);
      button.textContent=active?'取消检查':target==='dock'?'检查桌搭广播':'检查手环广播';
    }
  }
  function describeNearby({target,suffix},result){
    if(result==='radio')return 'Windows 蓝牙不可用。请先检查电脑的蓝牙开关。';
    if(result==='quiet')return 'Windows 没有收到新的低功耗蓝牙广播，无法判断设备是否在附近。请核对电脑蓝牙后重试。';
    if(target==='band'){
      const detail='广播不能确认设备归属或直连权限。请用「查找手环」核对经典蓝牙记录。';
      if(result==='nfcpid')return '收到产品编号匹配小米手环 9 NFC 的广播。'+detail;
      if(result==='band9pid')return '收到产品编号匹配手环 9 系列的广播，无法确认 NFC 版本。'+detail;
      if(result==='nfc')return '收到带 NFC 标记的手环 9 广播。'+detail;
      if(result==='band9')return '收到手环 9 系列广播，无法确认 NFC 版本。'+detail;
      if(result==='none')return '这次没收到匹配的手环广播，不能判断手环是否开机。请靠近电脑再查找，保留原绑定。';
    }else{
      if(result==='dock')return '收到尾号 '+suffix+' 的桌搭广播。请以麦克风和扬声器状态判断音频是否可用，尾号相同的设备也可能匹配。';
      if(result==='none')return '这次没收到尾号 '+suffix+' 的桌搭广播，不能判断是否关机。请核对供电和蓝牙音频，保留原配对。';
    }
    return '广播检查未完成。请检查 Windows 蓝牙是否可用，稍后再试。';
  }
  async function checkNearby(target){
    if(nearbyRun){
      if(nearbyRun.target===target){leaveNearby();nearbyControls();}
      return;
    }
    if(!allowNearby())return;
    const args={target};
    if(target==='dock'){
      args.suffix=snapshot.dock?.suffix;
      if(!isSuffix(args.suffix))return;
    }
    leaveNearby();
    const run=nearbyRun={...args,life:35000,until:Date.now()+35000};
    const box=nearbyBox(target);
    box.textContent='低功耗蓝牙广播检查中，约 7 秒…';box.dataset.tone='';box.hidden=false;
    nearbyControls();
    let reply;
    try{reply=await send('nearby',args,35000);}
    catch(e){reply={result:e?.message==='CANCELLED'?'cancelled':'unavailable'};}
    if(nearbyRun!==run)return;
    nearbyRun=null;
    if(reply.result==='cancelled' || !allowNearby() || target==='dock' && args.suffix!==snapshot.dock?.suffix ||
       run.until<=Date.now() || run.until>Date.now()+run.life){
      leaveNearby();nearbyControls();return;
    }
    nearbyHint={...args,life:60000,until:Date.now()+60000};
    box.textContent=describeNearby(args,reply.result);
    box.dataset.tone=(target==='dock'?reply.result==='dock':['nfc','band9','nfcpid','band9pid'].includes(reply.result))?'':'warn';
    nearbyTimer=setTimeout(nearbyControls,60010);
    nearbyControls();
    box.scrollIntoView?.({block:'nearest',behavior:'instant'});
  }
  for(const target of ['band','dock'])nearbyButton(target).addEventListener('click',()=>void checkNearby(target));
  function kitControl(kind,ready,present,available,missing){
    const button=$('save-'+kind+'-kit'),note=$(kind+'-kit-note');
    button.disabled=!ready || !present;
    button.hidden=!present;
    const mode=present?'present':'missing';
    if(ready && note.dataset.kit!==mode){
      note.dataset.kit=mode;
      note.textContent=present?available:missing;
    }
  }
  const releaseErrors={
    storage:'无法读取更新设置，请检查本机文件权限后重试。',
    not_found:'项目可能尚未公开，暂时无法查看发布记录。',
    empty:'暂时没有可用的正式版安装包。',
    network:'无法连接 GitHub，请检查网络后重试。',
    limit:'GitHub 暂时限制了请求次数，请稍后再试。',
    service:'未能从 GitHub 获取发布列表，请稍后重试。',
    format:'无法确认发布信息，请到发布页核对。'
  };
  let releaseBusy=false,releaseRetry=0,releaseTask='',releaseView=null;
  function releaseNote(message='',warn=false) {
    put('release-note',message);
    $('release-note').dataset.tone=warn?'warn':'';
  }
  function releaseInCall() {
    const voice=snapshot?.voice;
    return voice?.running && inCallPhase(voice.state);
  }
  function bundledUpgrade() {
    if(snapshot?.desktopOnly!==true)return null;
    const link=linkInfo();
    if(link.active){
      if(!link.confirmed || link.current.route!=='direct')return null;
      const v=bandVersion(link.current.version);
      return v && v<regularBuild?v:null;
    }
    const b=getBand();
    return !b.error && b.auth && b.installed && b.version && b.version<regularBuild?b.version:null;
  }
  function titleUpdates(pc,pet,local,value){
    const hint=$('update-hint'), band=pet || !!local;
    hint.hidden=!pc && !band;
    $('release-dot').hidden=hint.hidden;
    $('local-update').hidden=!local;
    put('local-update-note',local?'当前 '+petName(local)+'，电脑已随附 '+petName(regularBuild)+'。无需下载。':'');
    const text=pc && band?'2 项更新':pc?'电脑端有更新':pet?'手环有更新':local?'手环可升级':'';
    put('update-label',text);
    const detail=[pc && '电脑端 '+value.pc,band && '手环 '+(pet?'V'+value.pet:petName(regularBuild))].filter(Boolean).join('、');
    const destination=pc || pet?'软件更新':'设备连接';
    const label=text?text+'，'+detail+'。前往'+destination:'';
    hint.title=label;
    hint.setAttribute('aria-label',label);
    hint.dataset.target=pc || pet?'diag':local?'devices':'';
  }
  function showBundledUpgrade(){
    if(!bundledUpgrade())return;
    show('devices');
    jumpToSection('direct-settings');
  }
  $('update-hint').addEventListener('click',()=>{
    const hint=$('update-hint');
    if(hint.hidden)return;
    if(hint.dataset.target==='devices')showBundledUpgrade();
    else show('diag');
  });
  $('local-update-open').addEventListener('click',showBundledUpgrade);
  const desktopPhases={
    check:'正在核对版本和签名',delta:'正在下载增量包',rebuild:'正在合成新版本',
    fallback:'增量包不可用，准备下载完整包',full:'正在下载完整包',verify:'正在校验下载内容',
    stage:'正在准备新版文件',ready:'正在测试新版能否启动',restart:'正在备份，随后自动重启星眸'
  };
  const desktopErrors={
    UPDATE_MANUAL:'此版本还没有应用内更新包，请到发布页下载安装。',
    UPDATE_SIGNATURE:'无法验证发布签名，更新已停止。请核对发布页。',
    UPDATE_CHANGED:'可用版本已变化，请重新检查更新。',
    UPDATE_INVALID:'更新文件校验失败，原版已保留。请稍后重试。',
    UPDATE_LOCAL:'当前目录有改动。请保留原文件，从发布页下载到新目录。',
    UPDATE_STORAGE:'无法写入更新文件，请检查程序目录的写入权限和磁盘空间。',
    UPDATE_SPACE:'磁盘空间不足。请为新版和备份腾出空间再试。',
    UPDATE_BUSY:'程序文件正在使用。请结束通话、传输或占用星眸的插件后重试。',
    UPDATE_CALL:'请等 Dot 通话结束后再更新。',UPDATE_BAND:'请等手环操作结束后再更新。',
    UPDATE_NETWORK:'无法下载更新，请检查网络后重试。',UPDATE_TEST:'新版启动检查未通过，已保留当前版本。',
    UPDATE_CANCELLED:'已取消更新，仍在使用当前版本。'
  };
  let desktopJob=null,desktopError='',desktopNotified=false,desktopReporting=false;
  function reportDesktopRender(){
    if(desktopReporting || desktopNotified)return;
    desktopReporting=true;
    const report=async()=>{
      try{
        const answer=await send('desktopRendered',{},5500);
        if(answer.accepted && snapshot){
          desktopNotified=true;snapshot.desktopUpdated=true;
          releaseUI();notice('星眸已更新至 '+clean(snapshot.appVersion,24)+'，旧版已备份。');
        }
      }catch{}finally{desktopReporting=false;}
    };
    if(typeof window.requestAnimationFrame==='function')window.requestAnimationFrame(()=>window.requestAnimationFrame(report));
    else void report();
  }
  function updateSize(n){
    if(n<1024)return n+' B';
    if(n<1048576)return Math.round(n/1024)+' KB';
    return (n/1048576).toFixed(1)+' MB';
  }
  function desktopProgress({phase,value,total}){
    if(!desktopJob || desktopJob.committed || !Object.hasOwn(desktopPhases,phase) ||
       !Number.isSafeInteger(total) || total<0 || total>180000000 ||
       !Number.isSafeInteger(value) || value<0 || value>total)return;
    if(phase==='restart')desktopJob.committed=true;
    if(phase==='fallback')desktopJob.fallback=true;
    const bar=$('desktop-update-progress');
    if(total){bar.max=total;bar.value=value;}else bar.removeAttribute('value');
    put('desktop-update-size',total?updateSize(value)+' / '+updateSize(total)+'　'+Math.floor(value/total*100)+'%':'');
    const label=phase==='full' && desktopJob.fallback?'增量包不可用，正在下载完整包':desktopPhases[phase];
    put('desktop-update-phase',desktopJob.cancelling && !desktopJob.committed?'正在取消更新':label);
    $('release-cancel').disabled=desktopJob.cancelling || desktopJob.committed;
    $('release-cancel').hidden=desktopJob.committed;
  }
  function desktopControls(value,pc,locked){
    const active=!!desktopJob;
    const available=pc && Number.isSafeInteger(value.checked) && value.checked>0 &&
      /^(0|[1-9]\d{0,5})(\.(0|[1-9]\d{0,5})){2}$/.test(value.pc) && snapshot?.desktopOnly===true;
    $('release-install').disabled=locked || !available || dirty;
    $('release-install').hidden=active;
    $('release-check').className=available?'secondary':'primary';
    $('release-center').dataset.updating=active?'yes':'';
    $('desktop-update-meter').hidden=!active;
    $('release-cancel').hidden=!active || desktopJob.committed;
    $('release-cancel').disabled=!active || desktopJob.committed || desktopJob.cancelling;
    const success=!pc && snapshot?.desktopUpdated===true;
    const tip=active?'将保留设置和设备授权，手环应用不会自动升级。':
      (dirty && available?'有修改尚未保存，请先保存或撤销修改。':
       desktopErrors[desktopError] || (pc && releaseInCall()?'通话结束后可以更新。':
       available?'优先下载增量包，必要时改用完整包。校验通过后会备份当前版本并重启星眸。':
       pc?'请在发布页查看适用于当前版本的安装包。':
       success?'电脑端已更新至 '+clean(snapshot.appVersion,24)+'，旧版已备份。':
       '发现电脑端新版本后，可在这里更新。'));
    put('desktop-update-tip',tip);
    $('desktop-update-tip').dataset.tone=active?'':desktopError?desktopError==='UPDATE_CANCELLED'?'':'warn':success?'done':'';
  }
  $('release-install').addEventListener('click',async event=>{
    if(!event?.isTrusted || $('release-install').disabled || desktopJob || busy || releaseBusy ||
       dirty || releaseInCall() || !releaseView?.pcNew)return;
    const version=releaseView.pc;
    ++updateSequence;busy=releaseBusy=true;desktopError='';releaseTask='正在更新电脑端';
    desktopJob={committed:false,cancelling:false,fallback:false};
    releaseNote();controls();desktopProgress({phase:'check',value:0,total:0});
    try{
      const result=await send('installDesktop',{version},840000);
      if(result.restarting!==true)throw new Error('UPDATE_TEST');
      desktopProgress({phase:'restart',value:0,total:0});
    }catch(error){
      desktopError=Object.hasOwn(desktopErrors,error.message)?error.message:
        error.message==='BUSY'?'UPDATE_BUSY':error.message==='CANCELLED'?'UPDATE_CANCELLED':'UPDATE_TEST';
      desktopJob=null;busy=releaseBusy=false;releaseTask='';controls();requestLatest();
    }
  });
  $('release-cancel').addEventListener('click',async event=>{
    if(!event?.isTrusted || !desktopJob || desktopJob.committed || desktopJob.cancelling)return;
    const job=desktopJob;job.cancelling=true;$('release-cancel').disabled=true;
    put('desktop-update-phase','正在取消更新');
    try{await send('cancelDesktop');}
    catch{if(job===desktopJob && !job.committed){
      job.cancelling=false;$('release-cancel').disabled=false;
      put('desktop-update-phase','暂时无法取消，正在确认更新进度');
    }}
  });
  function releaseUI() {
    const value=releaseView||{};
    const blocked=busy || releaseBusy || !host || !snapshot || !releaseView;
    const message=releaseErrors[value.problem]||'';
    const pc=value.pcNew===true && !message, pet=value.petNew===true && !message;
    const isCall=releaseInCall();
    if(!releaseBusy)$('release-auto').checked=value.auto===true;
    $('release-auto').disabled=blocked;
    $('release-check').disabled=blocked || !!isCall;
    $('release-page').disabled=blocked;
    desktopControls(value,pc,blocked || !!isCall);
    $('release-page').hidden=false;
    $('release-help').hidden=!pet;
    const local=bundledUpgrade();
    titleUpdates(pc,pet,local,value);
    put('release-source','DocWorkBox/OrbitDesk');
    put('release-desktop',(snapshot?.appVersion||'—')+(pc?'　→　'+value.pc:''));
    put('release-pet','随附版本 '+petName(regularBuild)+(pet?'　→　V'+value.pet:''));
    $('release-desktop').dataset.new=pc?'yes':'';
    $('release-pet').dataset.new=pet?'yes':'';
    const stamp=Number.isSafeInteger(value.checked) && value.checked>0
      ? new Date(value.checked*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}):'';
    const ready=value.checked && (value.pc || value.pet);
    const label=releaseTask || (pc||pet?'有新版本':local?'手环可升级':message?'未能确认':ready?'检查完成':'尚未检查');
    badge('release-state',label,releaseTask?'':pc||pet||local?'ok':message?'warn':'');
    const parts=pc && pet?'电脑端和手环端均有新版':pc?'电脑端有新版':pet?'手环端有新版':
      value.pc && value.pet?'未发现更新':value.pc?'电脑端未发现更新，未找到手环安装包':'手环端未发现更新，未找到电脑安装包';
    put('release-result',releaseTask?releaseTask+'…':(local?'GitHub · ':'')+(message ||
      (isCall?'通话中，挂断后可以检查更新。':
       ready?parts+'　·　'+stamp:'检查电脑端和手环端是否有新版本。')));
  }
  async function releaseChange(kind) {
    if(busy || releaseBusy || !host || !snapshot || !releaseView)return;
    const save=kind==='save', auto=kind==='auto';
    if(!save && kind!=='page' && releaseInCall())return;
    const enabled=$('release-auto').checked===true;
    if(kind==='check')desktopError='';
    releaseBusy=true;
    releaseTask=save?'正在保存':kind==='page'?'正在打开':'正在检查';
    releaseNote();releaseUI();
    try {
      if(kind==='page'){
        if(!(await send('showReleases')).opened)throw new Error('NO_BROWSER');
        return;
      }
      const answer=save?await send('saveRelease',{auto:enabled}):
        await send(auto?'autoRelease':'checkRelease');
      if(!answer.updates || (save && answer.updates.auto!==enabled))throw new Error('BAD_REPLY');
      releaseView=answer.updates;
      releaseRetry=0;
    } catch (error) {
      if(auto)releaseRetry=Date.now()+60000;
      else {
        releaseNote(kind==='page'?'无法打开发布页，请检查默认浏览器。':error.message==='BUSY'?
          '请在当前操作结束后重试。':'操作未完成，请稍后重试。',true);
      }
    } finally {
      releaseBusy=false;releaseTask='';releaseUI();
    }
  }
  function receiveReleases(data) {
    if(!releaseBusy && data?.updates)releaseView=data.updates;
    releaseUI();
    if(!releaseBusy && releaseView?.due && releaseView.auto===true && !busy &&
       !document.hidden && Date.now()>=releaseRetry && !releaseInCall())void releaseChange('auto');
  }
  $('release-auto').addEventListener('change',event=>{
    if(event?.isTrusted && !$('release-auto').disabled)return releaseChange('save');
    releaseUI();
  });
  for(const key of ['check','page']){
    $('release-'+key).addEventListener('click',event=>{
      if(event?.isTrusted && !$('release-'+key).disabled)return releaseChange(key);
    });
  }
  function gestureControls(link,locked) {
    const d=link.current, toggle=$('gesture-control'), row=$('gesture-row');
    const eligible=link.active && d.route==='direct' && motionBuild(d.version);
    const known=eligible && ['off','starting','listening','unavailable'].includes(d.sense);
    const requested=eligible && d.sense_requested===true;
    const band=link.active?null:getBand();
    const version=link.active?(d.route==='direct'?bandVersion(d.version):null):
      band?.auth && !band.error && band.installed?band.version:null;
    const prior=version>=8 && version<17;
    row.hidden=false;
    $('gesture-upgrade').hidden=!prior;
    toggle.hidden=!eligible;
    const legacyMotion=version===17 || version===18;
    put('gesture-hint',prior?'手环桌宠 '+petName(version)+' 需升级至 '+petName(regularBuild)+'，才能摇晃微笑。':
      legacyMotion?'当前版本识别摇晃后会抬眉。升级至 '+petName(regularBuild)+' 可改为微笑。':
      '左右摇晃两下，播放「完成」的微笑。通话时暂停，电脑会记住这只手环的开关和灵敏度。');
    const unavailable=prior?'':link.active && link.phone?'动作互动仅支持电脑直连手环。':
      version!==null && !motionBuild(version)?'当前版本未确认支持动作互动。':
      !link.active?'电脑直连手环并运行星眸桌宠 V1 后可开启。':'等待手环版本回执。';
    toggle.checked=requested;
    toggle.disabled=locked || !eligible || (!requested && (!known || !link.canSend || d.fresh!==true));
    const level=$('motion-level');
    const tune=eligible && tunedMotion(d.version) && requested;
    $('motion-settings').hidden=!tune;
    level.disabled=!tune || locked || !link.canSend || d.fresh!==true || !known || d.sense==='unavailable';
    level.value=String([0,1,2].includes(d.motion_level)?d.motion_level:1);
    const at=typeof d.gesture_at==='string'?Date.parse(d.gesture_at):NaN;
    const when=Number.isFinite(at)?' · '+new Date(at).toLocaleTimeString('zh-CN',{hour12:false}):'';
    const latest=d.gesture==='shake'?'最近动作 · 摇晃'+
      (d.version===regularBuild && d.gesture_face==='done'?'微笑':'')+when:'';
    const note=!eligible?unavailable:!known||d.fresh!==true||link.away?'等待手环回执':
        !requested?(d.sense==='listening'?'正在关闭互动':''):
        d.sense==='unavailable'?'加速度计不可用，关闭后可重试':
        d.sense==='listening'?latest||'已开启，等待第一次动作':'正在开启互动';
    put('gesture-status',note);
    $('gesture-status').hidden=!note;
    const stage={bridge_received:'电脑已收到',sent_to_band:'已发给手环',device_confirmed:'手环已确认'};
    const ok=eligible && Object.hasOwn(labels,d.command_face) && Object.hasOwn(stage,d.command_stage);
    $('receipt-status').hidden=!ok;
    $('send-hint').hidden=ok;
    $('receipt-status').dataset.stage=ok?d.command_stage:'';
    $('gesture-status').dataset.sense=known && d.fresh===true?d.sense:'';
    put('receipt-status',ok?'最近指令 · '+labels[d.command_face]+' · '+stage[d.command_stage]:'');
  }
  $('gesture-control').addEventListener('change',event=>{
    const field=$('gesture-control'), enabled=field.checked;
    const link=linkInfo();
    if(!event?.isTrusted || field.disabled || !link.active || !motionBuild(link.current.version) || link.current.route!=='direct'){
      gestureControls(link,busy || !host);
      return;
    }
    return action(async()=>{
      const result=await send('setMotion',{enabled});
      link.current.sense_requested=enabled;
      if(result.remembered===false)notice('暂未识别到这只手环的本机记录，设置仅在当前连接生效。',true,true);
    });
  });
  $('motion-level').addEventListener('change',event=>{
    const field=$('motion-level'), level=field.value;
    const link=linkInfo(), d=link.current;
    if(!event?.isTrusted || field.disabled || !link.active || !link.canSend || !tunedMotion(d.version) ||
       d.route!=='direct' || d.fresh!==true || d.sense_requested!==true || !['0','1','2'].includes(level)){
      gestureControls(link,busy || !host);
      return;
    }
    return action(async()=>{
      const result=await send('setMotion',{enabled:true,level:Number(level)});
      if(result.remembered===false)notice('暂未识别到这只手环的本机记录，灵敏度仅在当前连接生效。',true,true);
      d.motion_level=Number(level);
    });
  });
  function controls() {
    releaseUI();
    nearbyControls();
    const voice=snapshot?.voice, dock=snapshot?.dock;
    const b=getBand();
    paintPetGuide(b,linkInfo());
    const ready=!!snapshot && !busy;
    const canEdit=ready && !!lastPrefs;
    const locked=busy || !host;
    for (const id of ['scan','setup','export','guide-check','verify','verify-desktop','import-pack','prompt']) $(id).disabled=locked;
    $('refresh').disabled=locked || !!refreshing;
    const link=linkInfo();
    const available=ready && !link.active;
    kitControl('band',ready,snapshot?.bandKit===true,
      '需要小米的应用安装权限。手环已装桌宠时可跳过。','此版本没有可保存的手环包。');
    kitControl('phone',ready,snapshot?.phoneKit===true,
      '手机安装包采用公开签名，请核对来源后再安装。','这个版本未附手机安装包。');
    $('scan-phones').disabled=!available || !hasBridge();
    $('phone-choice').disabled=!available || !hasBridge() || !phoneIds.length;
    $('link-phone').disabled=!available || !canLinkPhone();
    $('quick-band').disabled=!available || !canQuickLink(b,link);
    $('quick-upgrade').hidden=!canQuickUpgrade(b,link);
    $('quick-upgrade').disabled=!ready || $('quick-upgrade').hidden;
    $('scan').disabled=locked || link.active;
    $('band-history').disabled=locked || !available || !b.dev;
    $('device').disabled=busy || link.active || !b.devices.length || (b.devices.length===1 && !!b.dev);
    const free=available && !!b.dev && !b.dev.connected && !b.error;
    $('import-band').hidden=snapshot?.desktopOnly!==true;
    const hasAccountChoice=snapshot?.desktopOnly===true && !b.dev?.saved && !b.dev?.pending;
    $('owner-entry').hidden=$('owner-band').hidden=!hasAccountChoice;
    $('owner-band').disabled=!available || !canUseAccount(b,link);
    $('owner-band').textContent='从小米账号导入';
    $('owner-review').hidden=!hasAccountChoice || !b.dev?.connected || link.active;
    $('owner-review').disabled=$('owner-review').hidden || $('owner-band').disabled;
    $('owner-copy').textContent=b.dev?.connected?
      '可先导入，直连前请正常结束原连接。选「仅核对账号」会保留原连接，不保存授权。':
      '用原账号选择手环，验证后自动启动已安装的桌宠。支持中国大陆区已绑定的手环 9 NFC。';
    $('import-band').disabled=!available || !canImportBand(b,link);
    $('check-band').disabled=!free;
    $('pair-local').disabled=!available || !canEnroll(b,link);
    $('forget-band').hidden=b.dev?.saved!==true;
    $('forget-band').disabled=!available || b.dev?.saved!==true;
    $('install').disabled=!free || b.dev.pending===true || !b.auth || b.installed;
    $('open-band').disabled=!free || b.dev.pending===true || !b.installed;
    $('advanced-update').hidden=!$('quick-upgrade').hidden;
    $('upgrade').disabled=!ready || $('advanced-update').hidden || !stableUpgrade(b,link);
    $('link-band').hidden=link.active;
    $('link-band').disabled=canResume(b)?(!available || !canQuickLink(b,link)):(!free || b.dev.pending===true || !b.installed);
    resumePanel(b,link,locked);
    bandReminder();
    $('unlink-band').hidden=!link.active;
    $('unlink-band').disabled=locked || !link.active;
    $('observe-return').disabled=locked || link.active;
    returnMode(link);
    gestureControls(link,locked);
    const sweeping=link.active && link.current.sweep?.stage==='active';
    $('test-faces').hidden=sweeping;
    $('test-faces').disabled=locked || !sweepReady(link) || Date.now()<sweepRequestedUntil;
    $('cancel-faces').hidden=!sweeping;
    $('cancel-faces').disabled=locked || !sweeping;
    Array.from($('send-states').children).forEach((btn,i)=>{
      btn.disabled=locked || !link.canSend || sweeping;
      btn.dataset.current=sweeping && link.current.sweep.target===i?'active':'';
    });
    const chosen=isSuffix(dock?.suffix);
    inspection(voice,chosen);
    $('start').disabled=!ready || !voice?.bound || !!voice.running || !chosen || !dock?.online || !dock?.safe;
    $('show-panel').disabled=!ready || !voice?.bound || !chosen || !dock?.online || !dock?.safe ||
      (voice.running && !['LOCAL_KEYWORD','BUTTON_READY','PANEL_READY','LISTENING','SPEAKING','MIC_ONLY','DIALING'].includes(voice.state));
    $('stop').hidden=voice?.panel_only===true;
    $('stop').disabled=locked || (ready && !voice?.running);
    const inCall=!!voice?.running && !!voice.bound && inCallPhase(voice.state);
    $('hangup').disabled=!ready || !(inCall || voice?.panel_only);
    put('hangup',voice?.panel_only && !inCall?'关闭通话面板':'挂断通话');
    $('reconnect').disabled=!ready || !chosen || dock?.online===true;
    $('dock-history').disabled=!ready || !chosen || inCall || !!voice?.panel_only;
    refreshDockReview(dock?.suffix);
    $('voice-dock').hidden=!!(chosen && dock?.online && dock?.safe);
    if(voice?.running || !snapshot || offerUntil && Date.now()>=offerUntil){
      if(offerUntil && Date.now()>=offerUntil)put('new-dock-note','候选设备已过期，请重新查找。');
      if(newSpeakers.length)clearOffers();
    }
    $('new-dock-busy').hidden=!voice?.running;
    $('find-new-dock').disabled=!ready || !!voice?.running;
    $('new-dock-choice').disabled=!ready || !!voice?.running || !newSpeakers.some(x=>x.ticket);
    $('pair-new-dock').disabled=$('new-dock-choice').disabled || !selectedOffer();
    $('scan-docks').disabled=!ready;
    $('dock-choice').disabled=!ready || !pairedDocks.length || !!voice?.running || !!voice?.bound;
    $('choose-dock').disabled=$('dock-choice').disabled || !canSelectDock();
    $('unbind').hidden=!voice?.bound;$('unbind').disabled=!ready || !!voice?.running;
    $('setup').disabled=!ready || !chosen || !!voice?.running;
    const {keyword:candidate,nearWord}=prefs();
    const shortName=!nearWord && /^[\u4e00-\u9fff]{3,8}$/.test(candidate) &&
      (candidate.length>3 || !candidate.startsWith('你好'))?
      (candidate.startsWith('你好')?candidate.slice(2):candidate.slice(-2)):'';
    put('wake-level-tip',$('wake-level').value==='sensitive'?
      (shortName?'也可以只喊「'+shortName+'」。句中说到称呼或近音也可能发起通话。':
        nearWord?'放宽轻声和连读。已设置易混短语，请保留完整称呼。':'支持轻声和连读。句中说到唤醒词或近音也可能发起通话。'):
      $('wake-level').value==='strict'?'优先匹配完整读音。容易误唤醒时选这一档。':'适合日常语速、轻声和连读。经常漏听可选「灵敏」。');
    for (const id of ['keyword','near-word','wake-level','key','autostart','auto-reconnect','follow-work','key-tone','long-reply-wait','codex-config','codex-plugin']) $(id).disabled=!canEdit;
    $('quiet-standby').disabled=!canEdit || !!voice?.running;
    put('quiet-note',voice?.running?'关闭此开关可同时使用唤醒词和通话键。更改前请先停止待机。':'开启后仅用按键和托盘呼叫。关闭时可同时使用唤醒词和通话键。');
    put('autostart-note',$('quiet-standby').checked?'按键待机时不监听唤醒词。':'登录后进入语音待机，使用桌搭麦克风。');
    $('repeat-tip').hidden=$('wake-level').value==='sensitive' || !validWord(candidate) || /[a-z]/i.test(candidate) || candidate.at(-1)!==candidate.at(-2);
    const testWhy=nearWord && (!validWord(nearWord) || nearWord===candidate)?errors.INVALID_NEAR_WORD:
      keyTestBlock(voice,dock,true) || (!validWord(candidate)?'请输入中文、英文或中英混合唤醒词。':'');
    keyTestControls(voice,dock,ready);
    $('test-word').hidden=!!testingWord;
    $('test-word').disabled=!canEdit || !!testWhy;
    $('cancel-word').hidden=!testingWord;
    $('word-result').dataset.tone=testingWord || !(testWhy || wordFeedback)?'':
      (testWhy || !wordAccepted?'warn':'ok');
    if(!testingWord)put('word-result',testWhy || wordFeedback);
    $('discard').disabled=$('save').disabled=!canEdit || !dirty;
    put('edit-state',dirty?'有未保存的修改':'');
    updateSync(link,locked);
  }
  function keyTestBlock(voice,dock,word=false){
    if(!isSuffix(dock?.suffix))return '请先在设备连接页选择桌搭。';
    if(unknownPorts(dock))return unknownAudio;
    if(checkingAudio(dock))return meterHelp;
    if(!dock.online)return '请先连接桌搭。';
    if(!dock.safe)return '请先将系统声音切回其他扬声器。';
    if(!voice?.running)return '';
    if(voice.panel_only || inCallPhase(voice.state))return '请等通话结束或关闭通话面板后再测试。';
    if(!voice.fresh)return '本地待机状态暂不可用，请稍后重试。';
    if(voice.local_checks===true){
      if(voice.input_available===false || ['KEY_CHECK','WORD_CHECK','MANUAL','LOCKED','PANEL_READY'].includes(voice.state))
        return '桌搭正在使用，稍后可测试。';
      return '';
    }
    if(word || !voice.web || !['LOCAL_KEYWORD','BUTTON_READY'].includes(voice.state))return '请先在 Dot 通话页停止旧版待机。';
    return voice.key_test_supported===true?'':'当前待机来自旧版。请在 Dot 通话页停止并重新启动待机。';
  }
  function keyTestControls(voice,dock,ready){
    const block=keyTestBlock(voice,dock);
    $('test-key').hidden=testingKey;
    $('test-key').disabled=!ready || !host || !!block;
    $('cancel-key').hidden=!testingKey;
    $('cancel-key').disabled=keyCancelled;
    if(testingKey)return;
    if(keyFeedback && keyFeedback.suffix!==dock?.suffix)keyFeedback=null;
    const temporary=voice?.running && !['LOCAL_KEYWORD','BUTTON_READY'].includes(voice.state) && !inCallPhase(voice.state);
    const last=block && !temporary?null:keyFeedback;
    badge('key-result',last?.text || block,last?.ok?'ok':last || block?'warn':'');
  }
  function showKeyReady(){
    if(!testingKey || keyCancelled)return;
    badge('key-result','现在请短按一次桌搭麦克风键。15 秒内有效，请勿按其他媒体键。','ok');
  }
  function keyTestSummary(result){
    switch(result?.button){
      case 'PAUSE':return '已收到暂停指令，未拨号。若开麦时短按无反应，可切换到按键待机。';
      case 'PLAY':return '已收到播放指令，未拨号。待机时播放或暂停都能触发功能键。';
      case 'TIMEOUT':return '15 秒内未收到媒体键。请确认桌搭已连接，等提示出现后再短按。';
      case 'BUSY':return '媒体键或音频正被占用。请暂停其他播放，稍后重试。';
      case 'LOST':return '按键接收中断。请检查桌搭连接及是否有其他播放器启动。';
      default:return '未能确认按键结果，请重试。';
    }
  }
  $('test-key').addEventListener('click',event=>{
    if(!event?.isTrusted || page!=='keys' || document.hidden || $('test-key').disabled ||
      keyTestBlock(snapshot?.voice,snapshot?.dock))return;
    return action(async()=>{
      const suffix=snapshot.dock.suffix;
      testingKey=true;keyCancelled=false;keyFeedback=null;controls();
      badge('key-result','正在准备按键测试，请等提示再按。');
      try{
        const result=await send('testKey',{},45000);
        keyFeedback={suffix,text:keyTestSummary(result),ok:['PLAY','PAUSE'].includes(result.button)};
      }catch(e){
        const msg=Object.hasOwn(errors,e.message)?errors[e.message]:'按键测试未能完成，请重试。';
        keyFeedback={suffix,text:msg,ok:false};
      }finally{
        if(keyCancelled)keyFeedback={suffix,text:'已取消本次测试。',ok:false};
        testingKey=false;keyCancelled=false;
      }
    });
  });
  function cancelKey(){
    if(!testingKey || keyCancelled)return;
    keyCancelled=true;
    $('cancel-key').disabled=true;
    badge('key-result','正在取消按键测试…');
    void send('cancelKey').catch(failure);
  }
  $('cancel-key').addEventListener('click',cancelKey);
  function keyAvailability(v,config,d,link) {
    const role=['call','face','hangup'].includes(v.key_action)?v.key_action:'';
    const action={call:'发起通话',face:'切换表情',hangup:'挂断通话'}[role];
    const start=(role==='call' && ['call','toggle'].includes(config?.key)) || (role==='face' && config?.key==='face');
    const standby=start && !v.panel_only && v.web===true && isSuffix(d.suffix) && d.online===true && d.safe===true &&
      (config?.quietStandby===true ? v.state==='BUTTON_READY' : v.state==='LOCAL_KEYWORD');
    const ending=role==='hangup' && ['toggle','hangup'].includes(config?.key) && inCallPhase(v.state);
    const status=v.running && v.bound && v.fresh===true && (standby || ending)?v.key_status:'OFF';
    const ready=status==='READY';
    const dual=ready && standby && role==='call' && v.state==='LOCAL_KEYWORD' && v.dual_ready===true;
    let summary='未启动', tip='功能键尚未启动。';
    if(!config || !config.key || config.key==='none'){
      summary='保留原操作';tip='功能键已关闭，保留原来的媒体操作。';
    } else if(v.running){
      if(status==='WAIT_MEDIA'){
        summary='等待媒体空闲';tip=standby && v.state==='LOCAL_KEYWORD'?
          '已让出媒体键，仍可用唤醒词。播放结束后自动恢复按键。':'已让出媒体键。播放结束后会重新检查，等待期间请用托盘或通话面板。';
      } else if(status==='PLAY_ONLY'){
        summary='收到播放 · 未触发';tip='已忽略启动瞬间的播放指令。现在可以短按一次。';
      } else if(ready && role==='face' && !link.confirmed){
        summary='等待手环联动';tip='功能键已启用。请先开始手环联动，等桌宠回执后再切换表情。';
      } else if(ready){
        summary=(dual?'语音和按键双待 · ':'')+'等待接收 · '+action;
        if(role==='call' && Number.isSafeInteger(v.key_hits) && v.key_hits>=0)summary+=' · 本次待机已触发 '+v.key_hits+' 次';
        tip='正在等待接收媒体键，短按可'+action+'。其他设备的播放或暂停键也可能触发。';
        if(dual)tip='可说唤醒词，也可短按桌搭麦克风键发起通话。其他设备的播放或暂停键也可能触发。';
        else if(standby && !config.quietStandby)tip+='开麦时按键无反应，可到「按键与唤醒」测试。';
      } else if(status==='ARMING'){
        summary='正在检查';tip='正在检查媒体键，等显示「等待接收」后再使用。';
      } else if(status==='UNAVAILABLE'){
        summary='无法接收';tip='当前无法接收功能键，请用托盘或通话面板。';
      } else if(status==='PRESSED'){
        summary='已收到按键';tip='已收到按键。';
      } else if(config.key==='hangup'){
        summary='仅在通话时启用';tip='功能键仅在通话时用于挂断。';
      }
    }
    put('check-key',summary);put('key-activity',tip);put('key-availability',summary);
    const stamp=v?.key_event_at;
    const valid=v?.fresh===true && v.running===true && Number.isSafeInteger(stamp) &&
      stamp*1000<=Date.now() && Date.now()-stamp*1000<3600000;
    const cue=v?.key_tone==='sent'?' · 提示音已播放':v?.key_tone==='unavailable'?' · 提示音未播放':'';
    const receipt=!valid?'':v.key_event==='PLAY_ONLY'?'启动时收到播放指令 · 未触发':
      v.key_event==='PLAY'?'已收到播放指令'+cue:
      v.key_event==='PAUSE_SEEN'?'收到暂停指令 · 未确认操作':v.key_event==='PAUSE'?'已收到暂停指令'+cue:'';
    $('key-receipt').hidden=!receipt;
    put('key-receipt',receipt?new Date(stamp*1000).toLocaleTimeString('zh-CN',{hour12:false})+' · '+receipt:'');
    return !!(ready && role==='call' && (config?.key==='call' || config?.key==='toggle'));
  }
  // The dock exposes only a Windows read time. Never infer an actual sample time,
  // charging, or USB power from that value. The band sample belongs to the live link.
  let statusReadAt=0;
  const charges={charging:'充电中',unplugged:'未充电',full:'已充满',unknown:'供电未知'};
  const isPercent=n=>Number.isSafeInteger(n) && n>=0 && n<=100;
  const isBandSample=x=>x && isPercent(x.percent) && typeof x.charge==='string' && Object.hasOwn(charges,x.charge);
  function powerCell(kind,n,label,source=''){
    const id='home-'+kind;
    put(id+'-battery',label);
    $(id+'-battery').dataset.level=!isPercent(n)?'none':n<=15?'low':n<60?'half':n<90?'most':'full';
    $(id+'-battery').dataset.empty=n===0?'yes':'no';
    put(id+'-source',source);
    $(id+'-battery').title=source;
    $(id+'-battery').setAttribute('aria-describedby',id+'-source');
  }
  function homePower(link,d,chosen){
    const elapsed=Date.now()-statusReadAt;
    const current=snapshot && elapsed>=0 && elapsed<30000;
    const row=link.current, sample=row.power;
    const age=integer(row.power_age);
    const bandReason=!current?'电量待确认':!link.active || row.route!=='direct'?'电量待直连':
      !link.confirmed?'电量待更新':age!=='—' && age>210?'采样已过期':'电量待回报';
    if(current && link.confirmed && row.route==='direct' && isBandSample(sample) &&
       age!=='—' && age+Math.floor(elapsed/1000)<=210){
      const sec=age+Math.floor(elapsed/1000);
      powerCell('band',sample.percent,sample.percent+'% · '+charges[sample.charge],
        '联动手环 · '+(sec?duration(sec)+'前':'刚刚'));
    }else powerCell('band',null,bandReason);
    const ready=chosen && d.online===true && d.mic==='ready' && d.speaker==='ready';
    if(current && ready && isPercent(d.battery)){
      const at=new Date(statusReadAt).toLocaleTimeString('zh-CN',{hour12:false});
      powerCell('dock',d.battery,d.battery+'%','Windows 读取 '+at+' · 可能延迟');
    }else powerCell('dock',null,!current?'电量待确认':!chosen?'电量待选择':!ready?'电量待连接':'电量未报告');
  }
  // Read-only visual state. The finish and motion switch belong to this
  // WebView profile only. They never enter BLE, the account or voice settings.
  // Validated and supplied by the local desktop host only. No user paths or URLs.
  const shellFor=(name,file)=>{
    const png=window.orbitFinishes?.[name];
    return typeof png==='string' && png.length<120000 && /^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/]+=*$/.test(png)?png:file;
  };
  const shells={yellow:[shellFor('yellow','flash-yellow.png'),'闪电黄'],
    silver:[shellFor('silver','space-silver.png'),'太空银']};
  const skins={"orbit-v8":"frames","amber-cat":"theme1","tidal-byte":"theme2","sprout-glow":"theme3","neon-fault":"theme4","code-rain":"theme5","luma-pupil":"theme6","prompt-cursor":"theme7"};
  // Kept in sync with watch/src/common/sequence.js by the UI tests.
  const holds=[[1240,125,610,155,100,90,95,320],
    [260,165,220,180,290,160,190,240],
    [120,115,115,115,120,115,115,115],
    [510,165,155,210,420,175,140,170],
    [155,130,125,160,180,250,380,580],
    [620,140,225,160,640,130,250,180]];
  const desk={key:'',index:0,timer:0,source:'frames',state:'idle',finish:'yellow'};
  function localChoice(key,fallback){
    try{return window.localStorage?.getItem('orbit.ui.'+key)??fallback;}catch{return fallback;}
  }
  function keepChoice(key,value){
    if(key==='finish'?!['yellow','silver'].includes(value):key!=='motion'||!['1','0'].includes(value))return;
    if(key==='finish' && /^finish\.[0-9A-F]{4}$/.test(desk.finishKey))key=desk.finishKey;
    try{window.localStorage?.setItem('orbit.ui.'+key,value);}catch{/* Still usable with storage disabled. */}
  }
  function applyFinish(value,persist){
    desk.finish=value==='silver'?'silver':'yellow';
    const [src,label]=shells[desk.finish];
    $('dock-shell').src=$('preview-shell').src=src;
    $('dock-model').setAttribute('aria-label',label+'桌搭 · 星眸表情预览');
    for(const name of ['yellow','silver'])$('finish-'+name).setAttribute('aria-pressed',String(name===desk.finish));
    if(persist)keepChoice('finish',desk.finish);
  }
  function readAnimation(reply,state){
    const images=reply.frames?.[state];
    if(!Array.isArray(images) || images.length!==8 ||
      !images.every(x=>typeof x==='string' && x.length<512000 && /^data:image\/png;base64,[A-Za-z0-9+/]+=*$/.test(x)))throw new Error('INVALID_PACK');
    const delays=reply.delays?.[Object.keys(labels).indexOf(state)];
    return {images,times:images.map((_,i)=>Number.isInteger(delays?.[i])?Math.min(5000,Math.max(35,delays[i])):180)};
  }
  async function personalFrames(key,id,state){
    try{
      const anim=readAnimation(await send('frames',{id,state}),state);
      if(desk.key!==key)return;
      desk.animation=anim;desk.index=0;playDesk();
    }catch{
      if(desk.key!==key)return;
      put('dock-expression','预览不可用，请在表情库检查此套装。');
      $('dock-expression').hidden=false;
    }
  }
  function playDesk(){
    clearTimeout(desk.timer);desk.timer=0;
    if(page!=='overview' || document.hidden)return;
    const row=desk.animation?.times || holds[Object.keys(labels).indexOf(desk.state)];
    $('dock-eyes').src=desk.animation?.images[desk.index] || desk.source+'/'+desk.state+'-'+desk.index+'.png';
    if($('dock-motion').checked)desk.timer=setTimeout(()=>{
      desk.index=(desk.index+1)%row.length;
      playDesk();
    },row[desk.index]);
  }
  function updateDesk(link,v,restart=false){
    // The dock suffix selects only a local visual preference. It does not
    // prove the physical finish, authenticate a device or travel to the band.
    const suffix=snapshot?.dock?.suffix;
    const finishKey=isSuffix(suffix)?'finish.'+suffix:'finish';
    if(desk.finishKey!==finishKey){
      desk.finishKey=finishKey;
      applyFinish(localChoice(finishKey,localChoice('finish','yellow')),false);
    }
    const current=link.current;
    const age=Date.now()-statusReadAt;
    const fresh=age>=0 && age<15000 && link.confirmed && typeof current.reported_face==='string' &&
      Object.hasOwn(labels,current.reported_face);
    const seen=fresh?currentPack(link):'';
    const local=preferredPack(snapshot?.selected_pack) || preferredPack(face.selected);
    const custom=local && !Object.hasOwn(skins,local)?local:'';
    const shown=local || seen;
    const matchStock=!!seen && shown===seen && Object.hasOwn(skins,shown);
    const calling=age>=0 && age<15000 && v?.running===true && v.fresh===true && typeof v.state==='string' && inCallPhase(v.state);
    const connected=hasCurrentCall(v||{});
    const speaking=connected && v.state==='SPEAKING' && validTiming(v.attempt.signal);
    const liveVoice=age>=0 && age<15000 && v?.fresh===true;
    const ended=liveVoice && v.expression==='done' && Number.isInteger(v.expression_ms) &&
      v.expression_ms>0 && v.expression_ms<=2800 && age>=v.expression_ms;
    const expression=liveVoice && !ended && Object.hasOwn(labels,v.expression)?v.expression:null;
    const failed=!!snapshot && (link.problem || (link.active && link.ack && current.state==='ACK' && current.fresh===false) || !!snapshot.band?.error ||
      (isSuffix(snapshot.dock?.suffix) && snapshot.dock?.online===false && !unknownPorts(snapshot.dock)) ||
      (liveVoice && ['DOCK_OFFLINE','NO_CALL','NO_DUPLEX','MEDIA_LOST','ROUTE_CONFLICT','WEB_NOT_READY'].includes(v.state)));
    const preview=failed?'interrupted':expression || (calling?(connected?speaking?'working':'thinking':'waiting'):null);
    desk.state=preview || (fresh && !(ended && current.reported_face==='done')?current.reported_face:'idle');
    const matched=matchStock && current.reported_face===desk.state;
    desk.source=Object.hasOwn(skins,shown)?skins[shown]:'frames';
    const caption=matched?'手环回执 · '+labels[desk.state]:
      (local?'电脑预览 · '+(custom?'自定义':stockNames[local])+' · ':'')+labels[desk.state]+(local?'':'预览');
    put('dock-expression',caption);
    $('dock-expression').hidden=!fresh && !local && !preview;
    if(fresh)put('band-detail',link.phone?'手机联动':'蓝牙直连');
    $('dock-model').setAttribute('aria-label',shells[desk.finish][1]+'桌搭 · '+caption);
    const key=(custom?'local:'+custom:desk.source)+'/'+desk.state;
    if(restart || key!==desk.key){
      desk.key=key;desk.index=0;desk.animation=null;playDesk();
      if(custom && page==='overview' && !document.hidden)void personalFrames(key,custom,desk.state);
    }
  }
  function initDesk(){
    applyFinish(localChoice('finish','yellow'),false);
    for(const name of ['yellow','silver'])$('finish-'+name).addEventListener('click',()=>applyFinish(name,true));
    const motion=$('dock-motion');
    motion.checked=localChoice('motion',window.matchMedia('(prefers-reduced-motion: reduce)').matches?'0':'1')==='1';
    motion.addEventListener('change',()=>{
      keepChoice('motion',motion.checked?'1':'0');
      desk.index=0;playDesk();
    });
    updateDesk(linkInfo(),snapshot?.voice,true);
  }
  // The native meter checks physical IDs separately from Windows defaults.
  function defaultPlayback(d){
    switch(d.default_output){
      case 'dock':return ['其他媒体也可能从桌搭播放','Windows 已将桌搭选为默认播放设备。Dot 仍使用这只桌搭。若要分开播放，请为其他媒体选择可用的音箱或耳机。','桌搭'];
      case 'communications':return ['桌搭是默认通信设备','Dot 使用这只桌搭。其他通话软件也可能从桌搭播放。','仅通信使用桌搭'];
      case 'elsewhere':return ['系统默认播放在其他设备','Dot 使用已选桌搭，系统默认播放在其他设备。','其他设备'];
      default:return ['系统默认播放未确认','桌搭音频已就绪。Windows 默认播放设备未确认，Dot 仍可使用桌搭。','未确认'];
    }
  }
  const startDock='若已关机，长按电源键约 2 秒开机。';
  const outputHelp=v=>v?.running && !v.panel_only?
    '待机已暂停。若平时从显示器出声，请先唤醒显示器。原默认音频恢复后，待机会自动恢复。':
    '请在 Windows 声音设置中保留平时使用的默认输出和输入。桌搭仅用于 Dot 通话。';
  const missingBoth=d=>d?.mic==='missing' && d?.speaker==='missing';
  const unknownPorts=d=>d?.mic==='unknown'||d?.speaker==='unknown';
  const checkingAudio=d=>d?.online===true && d?.safe===false && d?.meter_pending===true;
  const meterHelp='桌搭已连接。Windows 暂时无法确认音频占用，星眸会自动重新检测。';
  const unknownAudio='正在核对音频设备，请稍后刷新。';
  function renderDockPorts(d,chosen) {
    const labels={ready:'已识别',missing:'未检测到',multiple:'检测到多个',unknown:'待确认'};
    const port=key=>!chosen?'待选择':typeof d[key]==='string' && Object.hasOwn(labels,d[key])?labels[d[key]]:'待确认';
    for(const id of ['mic','speaker']){
      put('dock-'+id,port(id));put('check-'+id,port(id));
    }
    const usb=d.usb, names={present:'已识别',removed:'未检测到',multiple:'有多个同类接口',unseen:'没有记录'};
    const state=typeof usb?.state==='string' && Object.hasOwn(names,usb.state)?usb.state:'unknown';
    let detail=names[state]||'待确认';
    put('dock-usb',detail);
    const n=usb?.age;
    if(['present','removed'].includes(state) && Number.isSafeInteger(n) && n>=0 && n<=2147483647){
      const age=n<60?'1 分钟内':n<3600?Math.floor(n/60)+' 分钟前':n<86400?Math.floor(n/3600)+' 小时前':Math.floor(n/86400)+' 天前';
      detail+=' · '+age+(state==='present'?'接入':'移除');
    }
    put('check-usb',detail);
    const portsReady=d.online===true && d.mic==='ready' && d.speaker==='ready';
    const battery=!chosen?'待选择':!portsReady?'待音频连接':
      isPercent(d.battery)?d.battery+'%':'未报告';
    put('dock-battery',battery);
    put('check-dock-battery',battery);
    put('dock-recovery',!snapshot?.settings?'回连设置待确认。':snapshot.settings.reconnect===true?
      '掉线回连已开启。符合条件时尝试一次，无法让已关机的音箱开机。':
      '掉线回连未开启。可在「按键与唤醒」中设置，已关机的音箱需要先开机。');
    if(d.mic==='multiple'||d.speaker==='multiple')return '检测到多个匹配的音频设备。请核对桌搭尾号，避免选错。';
    if(d.mic==='missing'&&d.speaker==='ready')return '只识别到扬声器。请在 Windows 声音设置的「输入」中检查桌搭麦克风。';
    if(d.mic==='ready'&&d.speaker==='missing')return '只识别到麦克风。请在 Windows 声音设置的「输出」中检查桌搭扬声器，保留原来的默认设备。';
    if(unknownPorts(d))return unknownAudio;
    if(missingBoth(d))return '蓝牙音频尚未连接。'+startDock+'已开机请直接点「回连当前桌搭」。';
    return '请检查桌搭电源和蓝牙音频连接。';
  }
  // The band may still be linked to a different app. That does not tell us if
  // the selected audio device, Dot page or keyword detector is ready.
  function inCallPhase(state) {
    return ['PANEL','KEYWORD','KEY','TRAY','DIALING','WAIT_FOR_USER_CALL','MIC_ONLY','LISTENING','SPEAKING','RELEASING'].includes(state);
  }
  function displayInterval(t){return t<1000?t+' 毫秒':(t/1000).toFixed(2)+' 秒';}
  function validTiming(t) {return Number.isSafeInteger(t) && t>=0 && t<=960000;}
  function hasCurrentCall(v) {
    const a=v.attempt;
    return v.running && v.fresh===true && v.web===true && ['LISTENING','SPEAKING'].includes(v.state)
      && !!a && validTiming(a.ui) && validTiming(a.duplex) && a.finish===undefined && a.result===undefined;
  }
  function callCard(v,d,settings,keyReady,service) {
    if(!v.bound || !v.running || !isSuffix(d.suffix))return null;
    const voice=(title,body,tone='',label=service)=>[label,title,body,'查看通话','voice',tone];
    const audio=(title,body)=>['检查桌搭',title,body,'查看音频设置','devices','warn','audio-settings'];
    const state=v.state;
    if(state==='DOCK_CHANGED')return audio('请核对桌搭',errors.DOCK_CHANGED);
    if(state==='SETTINGS_UNAVAILABLE')return voice('检查待机设置',errors.SETTINGS_UNAVAILABLE,'warn');
    if(d.online!==true){
      if(d.mic==='multiple'||d.speaker==='multiple')return audio('请核对桌搭','检测到多个匹配的音频设备。请检查桌搭尾号和 Windows 音频设备。');
      if(d.mic==='ready' && d.speaker==='missing')return audio('扬声器未连接','只识别到桌搭麦克风。请检查 Windows 声音设置中的输出，保留原来的默认设备。');
      if(d.mic==='missing' && d.speaker==='ready')return audio('麦克风未连接','只识别到桌搭扬声器。请在 Windows 声音设置中检查麦克风输入。');
      if(d.mic==='unknown'||d.speaker==='unknown')return audio('检查音频连接','暂时无法核对桌搭的麦克风和扬声器。请稍后刷新或查看音频设置。');
      return audio('桌搭音频离线','桌搭 '+d.suffix+' '+startDock+'已开机可直接回连，Dot 绑定仍保留。');
    }
    if(checkingAudio(d))return audio('正在核对音频占用',meterHelp);
    if(d.safe!==true || state==='CHECK_DEFAULT_OUTPUT')
      return audio('检查默认音频',outputHelp(v));
    if(v.fresh===false)
      return voice('等待状态更新','等待待机服务更新状态。若长时间没有变化，请停止待机，再重新开启。','warn','待机状态待确认');
    if(state==='KEY_CHECK' || state==='WORD_CHECK')return voice(
      state==='KEY_CHECK'?'正在测试按键':'正在测试唤醒词','测试仅在本机进行，期间不会拨号。测试结束后自动恢复待机。');
    if(state==='INPUT_RESUME')return voice('正在恢复本地待机','正在准备桌搭麦克风和功能键。');
    if(state==='LOGIN_REQUIRED')return voice('请重新登录 Dot','请先停止待机，在独立窗口重新登录并绑定自己的 Dot。','warn');
    if(state==='PAGE_CERTIFICATE')return voice('Dot 证书验证失败','无法验证 chatgpt.com 的证书。请检查网络或代理，恢复后无需重新绑定。','warn');
    if(!v.panel_only && (state==='PAGE_NETWORK' || state==='HOST_TIMEOUT'))
      return voice('正在重新连接 Dot', '通话页面暂时未就绪。星眸会自动重试加载，恢复待机后才能发起新通话。','warn');
    if(state==='NO_DOT_CALL'||state==='DIFFERENT_PAGE'||state==='AMBIGUOUS')
      return voice('检查 Dot 绑定','没有找到唯一匹配的通话入口。请先停止待机，再检查绑定和 Dot 昵称。','warn');
    if(state==='LOCKED')return voice('语音待机已暂停','电脑解锁后会重新检查桌搭和通话页面。');
    if(state==='MIC_BUSY')
      return voice('桌搭麦克风占用','桌搭麦克风正在使用中。可以用其他麦克风录音，请检查录制软件的附加音轨。释放后自动恢复待机。','warn');
    if(state==='AUDIO_BUSY')
      return voice('桌搭扬声器占用','桌搭扬声器正在使用中。请检查录制软件的监听输出或其他播放器。释放后自动恢复待机。','warn');
    if(state==='OTHER_INPUT'||state==='OTHER_OUTPUT')
      return voice(states[state],errors[state]+'请先结束那路音频，星眸会自动重新检查。','warn');
    if(state==='DOCK_OFFLINE'||state==='RECONNECTING'||state==='RECONNECTED')
      return voice('正在检查桌搭','已识别桌搭音频，正在等待待机服务确认。');
    if(v.fresh!==true || v.web!==true) {
      const note=v.panel_only?'等待通话面板加载并确认 Dot 昵称。':
        settings?.quietStandby?'托盘待机时不开麦。请等待服务确认通话页面和桌搭状态。':
        '等待待机服务确认通话页面和桌搭状态。';
      return voice('等待 Dot 就绪',note,'','正在检查');
    }
    if(['KEYWORD','KEY','TRAY','PANEL','DIALING'].includes(state))
      return voice('正在联系 Dot','正在准备通话。看到「Dot 通话中」后再说问题。');
    if(state==='WAIT_FOR_USER_CALL'){
      if(validTiming(v.attempt?.ui) && !validTiming(v.attempt?.capture))
        return voice('等待桌搭收音','Dot 通话界面已打开。麦克风接通后再说话。');
      return voice('等待接通','已发起呼叫，正在等待 Dot 打开通话界面。');
    }
    if(state==='MIC_ONLY')
      return voice('等待桌搭播放','桌搭已开始收音，正在等待播放通道就绪。');
    if(['LISTENING','SPEAKING'].includes(state) && !hasCurrentCall(v))
      return voice('正在确认通话','检测到双向音频，正在核对本次 Dot 通话界面和桌搭通道。');
    if(hasCurrentCall(v))
      return voice('Dot 通话中','当前使用桌搭 '+d.suffix+'。可在通话页查看音频状态或结束通话。','ok');
    if(state==='ROTATE')return voice('正在刷新待机','正在重新检查设备。请等待机就绪后再呼叫。');
    if(state==='RELEASING')return voice('正在结束通话','正在释放桌搭音频，待机恢复后可再次呼叫。');
    if(!v.panel_only && v.last_result==='ENDED' && ['ENDED','CONNECTING_DOT'].includes(state))
      return voice('正在恢复待机',settings?.quietStandby?'确认上次通话已结束后即可再次呼叫。':'正在重新检查 Dot 和桌搭。等「可以唤醒 Dot」出现后再说唤醒词。');
    if(state==='PANEL_READY' && v.panel_only)
      return voice('通话面板已就绪','在单独的通话面板核对昵称后发起本次呼叫。关闭面板后不进入待机。','ok');
    if(state==='LOCAL_KEYWORD' && !v.panel_only && !settings?.quietStandby && validWord(settings?.keyword))
      return voice('可以唤醒 Dot','请对桌搭说「'+fmt(settings.keyword)+'」'+
        (keyReady && v.dual_ready===true?'，或短按桌搭麦克风键':'')+'。看到「Dot 通话中」后再说问题。','ok');
    if(state==='BUTTON_READY' && !v.panel_only && settings?.quietStandby)
      return voice('Dot 正在待机',keyReady?'短按桌搭的麦克风键呼叫 Dot，也可从托盘发起。待机时不开麦。':
                      '右键单击托盘里的 Dot 图标，选择「呼叫已绑定的 Dot」。待机时不开麦。','ok');
    return voice('等待 Dot 就绪','请查看通话页的待机状态和最近一次呼叫结果。','',service);
  }

  function draw() {
    const s=snapshot, b=getBand(), d=s?.dock || {}, v=s?.voice || {};
    const link=linkInfo();
    directPanel(b,link);
    const online=d.online===true, safe=d.safe===true, paired=b.paired;
    const quiet=s?.settings?.quietStandby===true;
    const keyReady=keyAvailability(v,s?.settings,d,link);
    const service=!s?'未检测':v.running && v.fresh===false?'等待状态更新':
      v.running && v.web===false && ['LOCAL_KEYWORD','BUTTON_READY','PANEL_READY'].includes(v.state)?'等待通话页面':
      keyReady && v.dual_ready===true && !quiet && v.state==='LOCAL_KEYWORD'?'语音和按键双待':
      v.running && v.state==='BUTTON_READY' && !keyReady?'托盘待机':
      v.running ? Object.hasOwn(states,v.state)?states[v.state]:'运行中' : '已停止';
    const chosen=isSuffix(d.suffix), title='多功能桌搭'+(chosen?' '+d.suffix:'');
    const offline=renderDockPorts(d,chosen);
    const playback=defaultPlayback(d);
    const meterPending=checkingAudio(d), checkingPorts=chosen && !online && unknownPorts(d);
    const sound=!s?'未检测':!chosen?'待选择':checkingPorts?'待确认':!online?'未就绪':meterPending?'已连接':safe?'可用':'检查输出';
    const card=callCard(v,d,s?.settings,keyReady,service);
    const attention=bandAlert(link);
    const voiceTone=card?.[5]||'';
    const voiceState=!s?'未检测':!v.bound?'待绑定':!chosen?'待选择桌搭':!v.running?'待机未开启':checkingPorts?'音频待确认':!online?'音频离线':meterPending?'检测音频':v.running && !safe?'检查音频':service;
    const authState=b.current?'直连已验证':b.auth?'本次已验证':b.dev?.saved?'已保存，待验证':b.dev?'待验证':'等待手环';
    const empty=emptyBandView();
    const bandState=link.active || link.error ? link.title : !s?'未检测':b.error?'读取失败':b.dev?.connected?'系统已连接':b.installed?'已装桌宠':b.auth?'已验证':paired?'已配对':b.dev?b.record:b.devices.length?'待选择':empty[0];
    if(link.active || link.error || canResume(b))delete $('band-jump').dataset.section;
    else $('band-jump').dataset.section='direct-settings';
    badge('guide-dock-state',sound,safe?'ok':online?'warn':'');
    badge('guide-dot-state',!s?'未检测':v.bound?'已绑定':'待绑定',v.bound?'ok':'');
    badge('guide-band-state',bandState,link.confirmed?'ok':link.problem || (b.dev?.connected && !link.active)?'warn':'');
    badge('guide-codex-state',!s?'未检测':s?.settings?.workEvents?'已开启接收':'未开启接收',s?.settings?.workEvents?'ok':'');
    put('profile-state',!s?'状态未知':v.bound?'已绑定':'尚未绑定');
    put('version','Orbit Desk'+(s?.appVersion?'  '+clean(s.appVersion,24):''));
    put('build',clean(s?.appVersion,24)||'—');
    put('about-build','Windows · '+(clean(s?.appVersion,24)||'—'));
    put('band-detail', !s?'等待检测':b.error?'请检查电脑蓝牙':b.dev?.connected?'Windows 显示蓝牙已连接，星眸通信待确认':b.installed?'手环应用已确认，屏幕状态未知':b.auth?'可安装星眸桌宠':b.dev?(paired?'Windows 已配对，尚未确认在线':b.change?'本轮查找有变化，仍需验证手环授权':'Windows 有手环记录，可重新查找'):b.devices.length?'请选择目标手环':empty[1]);
    put('dock-title',title);put('dock-heading','小米手环'+title);
    put('dock-detail',!s?'等待检测':!chosen?'在设备连接页选择已配对的桌搭':checkingPorts?unknownAudio:meterPending?'音频占用待确认，稍后自动检测':!online?(missingBoth(d)?startDock:'需要麦克风和扬声器同时在线'):safe?playback[0]:'暂时无法确认音频占用');
    put('voice-detail',!s?'等待检测':!v.bound?'在独立窗口登录并选择你的 Dot':checkingPorts?unknownAudio:meterPending?'暂时无法核对音频占用，通话不可用':!v.running?(!chosen?'Dot 已保存，先选择桌搭':!online?'Dot 已保存，等待桌搭音频连接':quiet?'Dot 已保存，可开启按键待机':'Dot 已保存，点此开启语音唤醒'):!online?'暂时无法唤醒，请先确认桌搭音频':v.running && v.fresh===false?'等待待机服务更新状态':v.panel_only?'本次通话结束后不启用待机':quiet?'待机时不开麦 · 通过托盘或功能键呼叫':'本次唤醒词命中 '+integer(v.hits)+' 次');
    if(link.active)put('band-detail',(link.phone?'手机联动 · ':'')+(link.ack?'本次联动收到 '+integer(link.current.ack)+' 条回执':'尚未收到手环回执'));
    else if(s?.desktopOnly===true && b.dev && !b.dev.connected && !b.error && !b.auth){
      put('band-detail',(b.dev.saved_only?'本机记录':paired?'已配对':b.change?b.record:'Windows 有记录')+
        (b.dev.saved===true?'，授权待验证':'，星眸未连接 · 点此导入授权'));
    }
    if (!link.active && canResume(b))put('band-detail',s.band.resume?.connecting?'正在联动，请留意手环提示':
      link.error?'联动中断 · 可直接重试':s.band.resume?.paused?'已暂停联动':b.dev.connected?'蓝牙已连接 · 桌宠未联动':
      '本机已保存授权 · 桌宠未联动');
    badge('band-badge',link.confirmed && link.current.route==='direct'?'已联动':bandState,link.problem?'warn':link.active?(link.confirmed?'ok':''):b.auth?'ok':b.error?'warn':'');
    badge('dock-badge',sound,online?(safe?'ok':'warn'):'');
    badge('voice-badge',voiceState,voiceTone);
    const calling=v.running && v.fresh===true && inCallPhase(v.state);
    const hero = (calling && card) || attention || card || (!s?['等待连接','欢迎来到星眸','连接本机服务后，可以查看手环、桌搭和 Dot 的状态。','查看设备','devices','']:
      link.active?[link.title,link.confirmed?'已收到桌宠回执':'正在等待桌宠回执',link.confirmed?'在设备页查看动画帧数与保亮结果，或试着切换手环的表情。':'联动服务已启动。收到手环回执后，这里会更新连接状态。','查看联动','devices',link.confirmed?'ok':'']:
      canResume(b)?['手环联动',link.error?'恢复手环联动':'连接星眸桌宠','本机已有手环授权。可在设备状态卡片上直接联动。','查看联动','devices',link.error?'warn':'']:
      b.dev?.connected?[bandState,'已发现手环','Windows 显示蓝牙已连接。可以先检查这只手环的蓝牙验证记录，保留原绑定并单独设置 Dot 通话。','查看连接','devices','warn']:
      !b.auth && b.dev?.saved?[bandState,'核对手环连接','这只手环已有本机授权记录。确认当前设备后再验证连接，无需重新配对。','查看手环','devices','','direct-settings']:
      b.auth && !b.installed?['设备已验证','装上星眸桌宠','将桌宠安装到手环，在应用列表打开它。','查看安装步骤','devices','ok','step-install']:
      !chosen?['连接向导','设置你的桌搭','音箱可以单独用来和 Dot 通话。手环负责显示表情，可按现有授权选择连接方式。','打开设置向导','guide','']:
      meterPending?[sound,'正在核对音频占用',meterHelp,'查看音频设置','devices','warn','audio-settings']:
      !online?[sound,checkingPorts?'音频待确认':'桌搭音频离线',missingBoth(d)?'桌搭 '+d.suffix+' '+startDock+'已开机可直接回连。':offline,'查看音频设置','devices','warn','audio-settings']:
      !safe?[sound,'检查默认音频','保留平时使用的默认输入和输出，Dot 通话单独使用桌搭。','查看音频设置','devices','warn','audio-settings']:
      !v.bound?['桌搭可用','连接你的 Dot','在独立窗口中登录 ChatGPT，选择 Dot 对话后绑定。','设置通话','voice','ok']:
      [service, v.running ? 'Dot 的语音服务':quiet?'开启按键待机':'开启语音唤醒', quiet?'待机时不开麦。右键单击托盘图标即可呼叫 Dot。':'当前唤醒词为「'+fmt(s.settings?.keyword)+'」。可在通话页查看收音和播放状态。','查看通话','voice',v.running?'ok':'']);
    put('hero-label',hero[0]); put('hero-title',hero[1]); put('hero-body',hero[2]);
    $('hero-action').firstElementChild.textContent=hero[3]; $('hero-action').dataset.go=hero[4]; $('hero-signal').dataset.tone=hero[5];
    if(hero[6])$('hero-action').dataset.section=hero[6];
    else delete $('hero-action').dataset.section;
    // Match the local label in DeviceConsent even if the radio order changes.
    const label=x=>b.devices.length>1 && /^[a-f0-9]{16}$/.test(x.device_id)?x.device_id.slice(-6).toUpperCase()+' · ':'';
    const deviceOptions=b.devices.map(x=>[x.device_id,label(x)+(clean(x.name)||'小米手环 9 NFC')+' · '+(x.saved_only?'本机记录':x.connected?(link.active?'蓝牙已连接':'系统已连接'):x.paired?'已配对':'未配对')]);
    if(b.devices.length!==1 || !b.dev) deviceOptions.unshift(['',b.devices.length?'选择目标手环':link.active?'正在联动':bandState]);
    const optionKey=JSON.stringify(deviceOptions);
    if (optionKey!==$('device').dataset.options) {
      $('device').replaceChildren(...deviceOptions.map(([value,text])=>new Option(text,value)));
      $('device').dataset.options=optionKey;
    }
    $('device').value=selected;
    const explainEmpty=s && !b.devices.length && !link.active && !link.error && !b.error;
    $('channel').hidden=!b.dev && !explainEmpty;
    renderBandReview(b,link);
    put('channel',link.active?'查找或验证其他设备前，请先结束当前联动。':b.dev?.connected?(paired?'系统显示已连接且已配对。请先核对原管理端是否仍在使用这只手环。':'系统显示已连接，但未确认配对。可查看近期蓝牙验证记录。')+' 未取得授权码前，请保留原连接。':paired?'已配对，未确认在线。手环可用时可继续验证授权。':b.change?(b.change==='new'?'本轮新增一条手环记录。':'本轮查找时，Windows 更新了这只手环的记录。')+' 尚未建立连接，请先核对型号和授权。':'Windows 保留了这只手环的记录，未确认在线。可点「查找手环」检查记录是否更新。');
    if(!link.active && canResume(b))put('channel',b.dev.connected?'蓝牙已连，桌宠未联动。可直接重试，无需切换手机或重新配对。':'已保存授权，可以直接联动。');
    if(explainEmpty)put('channel',empty[2]);
    badge('pair-state',!s?'未检测':b.dev?.connected && !link.active?'系统已连接':paired?'已配对':b.dev?b.record:bandState,b.dev?.connected && !link.active?'warn':paired?'ok':'');
    badge('auth-state',authState,b.auth?'ok':'');
    badge('install-state',b.current?'运行中 '+petName(b.version):b.installed?'已确认安装':b.auth?'待安装':'等待验证',b.installed?'ok':'');
    showBuilds(b,link);
    badge('link-state',link.title,link.problem?'warn':link.confirmed?'ok':'');
    put('link-title',link.active?(link.phone?'通过手机联动星眸桌宠':'直连星眸桌宠'):'星眸桌宠');
    put('phone-note',link.active?(link.phone?'正在使用手机中转。可在上方或手机上点「结束联动」。':'请先结束电脑直连，再通过手机联动。'):
      !phonesListed?'只查看已配对手机，不会自动连接。':!phoneIds.length?'未找到名称唯一的已配对手机。请检查 Windows 蓝牙配对，避免使用相同的设备名。':
      '只选择已开启「星眸互联」的手机。本次结束后，需要重新选择。');
    const err=link.current.error;
    put('link-guide',link.active && !link.phone && link.current.state==='STARTING'?'正在连接蓝牙。请看手环，若有连接提示请点同意。':
      link.error?(typeof err==='string' && Object.hasOwn(errors,err)?errors[err]:'连接已中断。请检查手环连接后重试。'):
      petGuide && petGuide.id===selected?'请在手环应用列表点开「星眸桌宠」。已看到眼睛就等待回执，无需重装。':
      attention?attention[2]:
      !link.active && link.current.end==='not_returned'?'等候 90 秒仍未确认新动画，联动已结束。请在手环打开星眸桌宠后重新联动。':
      link.active?(link.confirmed?'已收到桌宠运行回执。可直接切换表情，或在下方查看版本。':'正在等待新回执，请保持星眸桌宠在手环前台。'):
      canResume(b)?'手环已保存，可直接启动桌宠并联动。':
      b.installed?'授权后尝试打开桌宠，保持连接以接收手环回执。':'先验证手环并确认已安装桌宠。');
    $('link-data').hidden=!link.active;
    put('link-ack',integer(link.current.ack)); put('link-frames',link.ack?integer(link.current.frames):'—');
    put('link-light',link.confirmed && link.current.light==='held'?'成功':'未确认');
    put('check-link',link.title);
    displayHealth(link);
    for (const [k,val] of Object.entries({pair:paired,auth:b.auth,install:b.installed})) $('step-'+k).classList.toggle('complete',val);
    badge('audio-state',sound,online && safe?'ok':'');
    put('dock-explain',v.bound?'更换桌搭前，请在 Dot 通话页停止待机并解除本机绑定。':
      dockScanned && !pairedDocks.length?'没有找到已配对的桌搭。请在 Windows 添加蓝牙音频设备后再查找。':
      '请按蓝牙名称核对尾号。无法区分同名设备或音频不完整时，程序会暂停连接。');
    homePower(link,d,chosen);
    updateDesk(link,v);
    put('route-detail',!s?'等待检测。':!chosen?'选择设备后再检查收音和播放。':!online?offline:meterPending?meterHelp:safe?playback[1]:'其他媒体也可能从桌搭出声。'+outputHelp(v));
    put('setup',v.bound?'重新绑定':'绑定 Dot');
    put('binding', !s?'等待检测':!chosen?'请先到设备连接页选择通话桌搭。':v.bound?'已保存与桌搭 '+d.suffix+' 的绑定。通话时仍需有效登录。':'在独立窗口登录 ChatGPT 并选择你的 Dot。');
    badge('listen-state',v.running?voiceState:service,voiceTone);
    put('phrase-label',v.panel_only?'通话面板':quiet?'按键和托盘':'当前唤醒词');
    put('phrase',v.panel_only?'单次通话':quiet?'待机时不开麦':fmt(s?.settings?.keyword));
    put('start-label',quiet?'开启按键待机':'开启唤醒');
    put('mic-info',(quiet || v.panel_only?'等待手动呼叫时不开麦。发起通话后会启用桌搭麦克风。':'语音待机时在本机检测唤醒词，近音也可能触发。')+'接通后语音会发送给 ChatGPT。出声计数只代表检测到音频信号。');
    put('voice-guide',!s?'等待本机服务响应。':!chosen?errors.CHOOSE_DOCK:!v.bound?'在独立窗口登录 ChatGPT，打开个人 Dot，填写页面顶部的昵称并确认授权。':
      card?card[2]:v.state==='DOCK_CHANGED'?errors.DOCK_CHANGED:
      v.state==='SETTINGS_UNAVAILABLE'?errors.SETTINGS_UNAVAILABLE:
      !online?'Dot 绑定仍保留。'+(missingBoth(d)?startDock+'已开机可在设备连接页回连桌搭 '+d.suffix+'。':offline):
      meterPending?meterHelp:!safe?'请先将默认播放切回原来的设备。':
      v.state==='LOGIN_REQUIRED'?'登录状态已失效。请先停止待机，再重新登录并绑定 Dot。':
      v.state==='NO_DOT_CALL'?'尚未匹配 Dot 名称和通话入口。若已改名，请停止待机后重新绑定。':
      v.panel_only?'在通话面板中确认昵称并发起通话。关闭面板或挂断后恢复原设置。':
      !v.running?'可直接打开通话面板呼叫一次，无需开启待机。'+(quiet?'开启按键待机后，可通过托盘或指定按键呼叫。':'开启唤醒后可以说出唤醒词。'):
      quiet?'右键单击托盘中的 Dot 图标，选择「呼叫已绑定的 Dot」，也可使用通话面板。':
      '看到本地监听状态后，说出唤醒词。只有双向音频建立后才能对话。');
    const setup=v.setup;
    const showSetup=online && safe && chosen && v.running===true && v.bound===true && v.web===true &&
      v.fresh===true && !v.panel_only && v.state===(quiet?'BUTTON_READY':'LOCAL_KEYWORD') &&
      !!setup && validTiming(setup.page) && validTiming(setup.ready) && setup.page<=setup.ready && setup.ready<=90000;
    const hints={
      SOUND:'麦克风有声音，尚未匹配唤醒词。',
      SIMILAR:'听到近音，仍在监听，可以直接再喊。',
      ENDING:'末尾没听清，仍在监听，可以直接再喊。'
    };
    const displayHint=!quiet && online && safe && chosen && v.running===true && v.bound===true &&
      v.web===true && v.fresh===true && !v.panel_only && v.state==='LOCAL_KEYWORD' &&
      typeof v.hint==='string' && Object.hasOwn(hints,v.hint);
    $('wake-feedback').hidden=!displayHint;
    put('wake-feedback',displayHint?hints[v.hint]:'');
    $('setup-elapsed').hidden=!showSetup;
    const retried=showSetup && Number.isSafeInteger(setup.retries) && setup.retries>0 && setup.retries<=999 &&
      Number.isSafeInteger(setup.total) && setup.ready<=setup.total && setup.total<=3600000;
    const hasResume=showSetup && v.last_result==='ENDED' && validTiming(setup.resume) &&
      (retried?setup.total:setup.ready)<=setup.resume && setup.resume<=90000;
    const hasDual=hasResume && !quiet && v.dual_ready===true && v.idle_media===true &&
      validTiming(setup.dual) && setup.resume<=setup.dual && setup.dual<=90000;
    const voiceLive=online && safe && chosen && v.running===true && v.web===true && v.bound===true &&
      v.fresh===true && !quiet && !v.panel_only;
    const listening=voiceLive && v.state==='LOCAL_KEYWORD';
    const restoring=voiceLive && (v.state==='RELEASING' || (v.state==='CONNECTING_DOT' && v.last_result==='ENDED'));
    put('wake-now',!voiceLive?'':restoring?'正在恢复，暂不可唤醒':
      listening?(displayHint?({SOUND:'有声音',SIMILAR:'听到近音，仍在监听',ENDING:'末尾较轻，仍在监听'})[v.hint]:'可以唤醒'):
      hasCurrentCall(v)?'双向通话中':'');
    $('wake-now').dataset.tone=restoring || (displayHint && v.hint!=='SOUND')?'wait':displayHint?'input':'';
    if(listening)put('voice-detail','唤醒词命中 '+integer(v.hits)+' 次'+
      (keyReady && v.dual_ready===true?' · 按键呼叫 '+integer(v.key_hits)+' 次':'')+(hasResume?' · 上次恢复用时 '+displayInterval(setup.resume):'')+
      (displayHint && v.hint==='SOUND'?' · 正在听唤醒词':''));
    if(restoring)put('voice-detail',v.state==='RELEASING'?'正在释放上一通的音频，等「可以唤醒」出现再说。':'上一通已结束，正在重新检查 Dot 通话页面。');
    if(v.running && ['WORD_CHECK','KEY_CHECK'].includes(v.state))put('voice-detail','本地测试中，结束后自动恢复待机。');
    if(v.running && v.state==='INPUT_RESUME')put('voice-detail','正在恢复本地按键和语音。');
    if(online && safe && v.running && v.bound && v.fresh===true){
      if(v.state==='MIC_BUSY')put('voice-detail','桌搭麦克风空闲后自动恢复');
      if(v.state==='AUDIO_BUSY')put('voice-detail','桌搭扬声器空闲后自动恢复');
      if(v.state==='OTHER_INPUT'||v.state==='OTHER_OUTPUT')put('voice-detail',errors[v.state]);
    }
    if(voiceLive && v.state==='PAGE_CERTIFICATE')put('voice-detail','请检查网络或代理，恢复后无需重新绑定。');
    const recovery={
      FRESH:'通话页已刷新。',IDLE:'页面已复用。',ZERO:'静音播放已释放，页面已复用。',DRAIN:'音频资源未完全释放，已重新加载。',
      TRACK:'麦克风轨道尚未退出，已重新加载。',PLAYBACK:'播放仍在占用，已重新加载。',
      BUTTON:'未能及时核对通话入口，已重新加载。',RESET:'页面重新核验后恢复。',LIMIT:'页面已达复用上限，已重新加载。',
      UI:'通话界面状态未确认，已重新加载。',SIGNAL:'双向音频未确认，已重新加载。'
    };
    const why=hasResume && typeof setup.handoff==='string' && Object.hasOwn(recovery,setup.handoff)?
      recovery[setup.handoff]:'';
    put('setup-elapsed',hasResume?
      '上次通话释放音频后，恢复'+(quiet?'手动待机':'本地监听')+'用时 '+displayInterval(setup.resume)+'。'+
        (hasDual?'语音和按键双待用时 '+displayInterval(setup.dual)+'。':'')+
        (retried?'Dot 页面重试了 '+setup.retries+' 次。':why)+(quiet?'现在可再次呼叫。':'现在可以再说唤醒词。'):
      retried?'Dot 页面重试了 '+setup.retries+' 次。首次准备到待机共用 '+displayInterval(setup.total)+
        '，最后一次准备耗时 '+displayInterval(setup.ready)+'。':
      showSetup?'音频检查通过后，'+(quiet?'进入手动待机':'准备本地监听')+'用时 '+displayInterval(setup.ready)+
      '，其中等到 Dot 页面就绪用了 '+displayInterval(setup.page)+'。':'');
    put('hits',integer(v.hits)); put('duplex',integer(v.duplex));put('signal',integer(v.output_signal));
    const source=({KEYWORD:'唤醒词',KEY:'功能键',TRAY:'托盘',PANEL:'通话面板'})[v.last_trigger];
    drawAttempt(v,source);
    put('trigger-detail',s?'功能键呼叫 '+integer(v.key_hits)+' 次，托盘呼叫 '+integer(v.tray_hits)+' 次，面板呼叫 '+integer(v.panel_hits??0)+' 次。'+(source?'最近一次来自'+source+'。':''):'');
    put('check-auth',s?authState:'—');put('check-audio',sound);
    put('check-safe',!online?'待确认':playback[2]);
    put('check-dot',!s?'—':v.bound?'已绑定':'尚未绑定');put('check-voice',service);
    put('check-last',Object.hasOwn(states,v.last_result)?states[v.last_result]:'暂无已知结果');
    put('check-evidence',v.call_ui_and_audio===true?(hasCurrentCall(v)?'已检测到':'上次已检测到'):!v.running?'—':'尚未检测到');
    controls();
  }
  function integer(x){return Number.isSafeInteger(x) && x>=0?x:'—';}
  function drawAttempt(voice,source) {
    const record=voice.attempt;
    const show=typeof source==='string' && !!record && typeof record==='object' && !Array.isArray(record);
    $('call-trace').hidden=!show;
    if(!show)return;
    const valid=validTiming;
    const duration=t=>!valid(t)?'—':displayInterval(t);
    for(const key of ['dial','capture','ui','duplex','signal','finish'])put('timing-'+key,duration(record[key]));
    const result=typeof record.result==='string' && Object.hasOwn(states,record.result)?record.result:'';
    const normal=['ENDED','STOPPED','CANCELLED','CALL_LIMIT'].includes(result);
    const verified=valid(record.signal) && valid(record.ui);
    const outcome=result?states[result]:voice.running?(voice.fresh===false?'等待状态更新':'进行中'):'记录中断';
    badge('call-outcome',outcome,result && !normal?'warn':verified?'ok':'');
    put('call-origin',source+'触发 · 从电脑收到呼叫指令起计时，未检测到的阶段显示为「—」。');
    const notes={
      STOPPED:'本轮呼叫已停止。下一次呼叫前，请先确认待机状态。',
      CALL_LIMIT:record.limit==='NO_REPLY_60'?
        (valid(record.signal)?'连续 60 秒未检测到 Dot 回复，通话已结束。需要长时间讲述时，可在「按键与唤醒」延长等待时间。':'接通后 60 秒未检测到 Dot 首次回复，通话已结束。'):
        record.limit==='NO_REPLY_180'?'连续 3 分钟未检测到 Dot 回复，通话已结束。':
        record.limit==='DURATION_900'?'本次通话已满 15 分钟，已自动结束。':'本轮通话达到时限，已自动结束。',
      DIAL_REFUSED:'通话入口或当前对话发生变化。请核对绑定的昵称和通话入口。',
      WEB_MULTIPLE:'通话窗口找到多个相符的设备。请检查是否连接了相同尾号的桌搭。',
      WEB_PAIR:'未找到配套的桌搭音频设备。请在「设备连接」检查音箱和麦克风是否都在线。',
      WEB_INPUT:'通话窗口找到了扬声器，缺少桌搭麦克风。请检查麦克风权限和蓝牙免提连接。',
      WEB_OUTPUT:'通话窗口找到了麦克风，缺少桌搭扬声器。请检查蓝牙音频连接。系统默认输出保持不变。',
      WEB_LABELS:'通话窗口看不到或无法核对设备名称。请检查麦克风权限和音频设备名称。',
      WEB_ROUTE:'未能为通话指定桌搭音频。请检查设备连接与通话授权。系统默认输出保持不变。',
      DIFFERENT_PAGE:'呼叫时页面发生变化，本次未拨号。请在「Dot 通话」核对绑定。',
      NO_DOT_CALL:'未匹配到已绑定的昵称和可用的通话入口。请先检查 Dot 绑定。',
      AMBIGUOUS:'出现了多个通话入口。为避免拨错，已取消本次呼叫。',
      IN_USE:'页面上已有通话，已取消本次呼叫。',
      STALE:'等待设备或页面响应超时，已取消呼叫。请在就绪后重新触发。',
      HOST_TIMEOUT:'通话窗口未及时响应。请核对网络和登录状态。',
      WEB_NOT_READY:'通话页未就绪。请检查登录状态与所选 Dot 的通话入口。',
      ROUTE_CONFLICT:'已停止本轮呼叫。请将普通播放留在原设备，并检查其他程序是否在使用桌搭。',
      MEDIA_LOST:'通话期间无法继续确认桌搭音频。请核对底座电源和蓝牙连接。',
      NO_CALL:'未检测到本次通话收音。请核对麦克风权限和桌搭连接。',
      NO_DUPLEX:'未同时检测到收音和播放。请检查桌搭的两个音频设备是否都在线。'
    };
    const routing={
      PORTS_LOST:'通话检查时，桌搭的麦克风和扬声器同时离线。回到本地监听或按键待机后，可重新呼叫。',
      MIC_LOST:'通话检查时，桌搭麦克风离线。请检查蓝牙免提连接。',
      SPEAKER_LOST:'通话检查时，桌搭扬声器离线。请检查蓝牙音频连接。',
      INPUT_BUSY:'检测到其他程序使用桌搭麦克风，本轮已停止。空闲后可重新呼叫。',
      OUTPUT_BUSY:'检测到其他程序正在向桌搭播放声音，本轮已停止。',
      INPUT_CHANGED:'通话窗口使用了其他输入设备，本轮已停止。请确认桌搭麦克风可用。',
      OUTPUT_CHANGED:'通话窗口在其他输出设备上打开了播放通道。为避免串音，本轮已停止。请确认桌搭扬声器可用。',
      DEFAULT:'桌搭成为系统默认播放设备，本轮已停止。请把普通播放切回原设备。',
      LOCK:'Windows 锁屏，本轮已停止。',
      MULTIPLE:'多个音频端口匹配所选桌搭，暂时无法确认设备。',
      IN_USE:'呼叫前桌搭音频已被占用，本轮没有拨号。',
      METER:'无法确认音频设备的状态，本轮已停止。'
    };
    if(record.issue==='PORTS_LOST' && valid(record.duplex)){
      if(record.first_issue==='MIC_LOST')routing.PORTS_LOST='先检测到麦克风离线，通话释放后复查发现扬声器也离线了。待机恢复后可重新呼叫。';
      if(record.first_issue==='SPEAKER_LOST')routing.PORTS_LOST='先检测到扬声器离线，通话释放后复查发现麦克风也离线了。待机恢复后可重新呼叫。';
    }
    const buttonEnd=result==='STOPPED' && record.end_source==='KEY' && !Object.hasOwn(record,'issue') &&
      !Object.hasOwn(record,'first_issue') && ['dial','capture','ui','duplex','signal','finish'].every(k=>valid(record[k])) &&
      record.dial<=record.capture && record.capture<=record.duplex && record.duplex<=record.signal &&
      record.signal<=record.finish && record.dial<=record.ui && record.ui<=record.finish;
    const shown=valid(record.dial) && valid(record.ui) && record.ui>=record.dial;
    if(shown && !valid(record.capture) && valid(record.finish) && record.finish>=record.ui)
      notes.NO_CALL='Dot 通话界面已打开，但未检测到桌搭收音。请等待机恢复后再呼叫。';
    if(!valid(record.capture) && result==='NO_CALL' && typeof record.capture_status==='string'){
      const micStatus={
        NOT_ASKED:'本次通话页未请求麦克风。待机恢复后可再次呼叫。',
        PENDING:'通话页已请求桌搭麦克风，但没有完成收音初始化。',
        BUSY:'打开桌搭麦克风时设备正忙。请等音频通道空闲后再试。',
        DENIED:'通话窗口的收音请求被拒绝。请检查 Windows 的麦克风权限。',
        MISSING:'通话时未找到指定的桌搭麦克风。请核对蓝牙连接和输入设备。',
        FAILED:'通话页启动收音失败。请检查桌搭连接后再试。',
        OPENED:'通话页已打开麦克风，但 Windows 未检测到本次通话的桌搭收音。'
      };
      if(Object.hasOwn(micStatus,record.capture_status))notes.NO_CALL=micStatus[record.capture_status];
    }
    const waitingForAudio=!result && voice.running && voice.fresh===true && (
      voice.state==='WAIT_FOR_USER_CALL' && shown && !valid(record.capture)?
        '通话界面已打开，正在等待桌搭收音。':
      voice.state==='MIC_ONLY' && valid(record.capture) && !valid(record.duplex)?
        '桌搭已开始收音，正在等待播放通道。':'');
    if(buttonEnd)notes.STOPPED='本次通话由媒体键挂断。再次按键呼叫前，请等功能键恢复可用。';
    const specific=result==='ROUTE_CONFLICT' && typeof record.issue==='string' &&
      Object.hasOwn(routing,record.issue) && routing[record.issue];
    put('call-note',specific || notes[result] || waitingForAudio || (verified?'本轮已检测到通话界面和桌搭输出信号。':
      valid(record.signal)?'已检测到输出信号，尚未确认通话界面。':
      valid(record.duplex)?'已建立双向音频，尚未检测到输出信号。':
      !result && voice.running && voice.fresh!==false?'正在等待通话界面和桌搭音频。':'本轮没有记录到完整的双向音频。'));
  }
  function duration(total){
    if(integer(total)==='—')return '—';
    const hours=Math.floor(total/3600), minutes=Math.floor(total%3600/60);
    return (hours?hours+' 小时 ':'')+(hours || minutes?minutes+' 分 ':'')+total%60+' 秒';
  }
  function sweepReady(link) {
    const d=link.current,v=snapshot?.voice;
    return link.confirmed && (link.phone || d.route==='direct') && d.light==='held' &&
      !['hide','exit','gap'].includes(d.last_event) && !['syncing','confirming'].includes(d.sync) &&
      d.sweep?.stage!=='active' && !(v?.running && inCallPhase(v.state));
  }
  function displaySweep(link) {
    const s=link.current.sweep;
    const reasons={cancel:'已停止',manual:'已手动切换',voice:'已切到通话',theme:'正在同步表情包',
      disconnected:'联动已断开',timeout:'等待回执超时',hide:'桌宠已隐藏',exit:'桌宠已退出',
      gap:'回执不连续',lamp:'未确认保亮',stale:'请等待新回执'};
    let text='';
    if(s && Number.isInteger(s.count) && s.count>=0 && s.count<=6) {
      const count=s.count+' / 6';
      if(s.stage==='active' && Number.isInteger(s.target) && s.target>=0 && s.target<6)
        text='已确认 '+count+' · 正在测试「'+Object.values(labels)[s.target]+'」';
      else if(s.stage==='passed' && s.count===6 && Number.isInteger(s.max_ms) && s.max_ms>=0 && s.max_ms<=8000)
        text='收到 6 / 6 种表情和新动画帧 · 最慢回执 '+s.max_ms+' 毫秒';
      else if(['stopped','failed'].includes(s.stage) && Object.hasOwn(reasons,s.reason))
        text='已确认 '+count+' · '+reasons[s.reason];
    }
    put('check-sweep',text || '—');
    put('sweep-note',text || (sweepReady(link)?'每次收到表情和新动画帧后，再停留约 2 秒。':'请等待新的保亮回执。通话或传图时会停止轮测。'));
  }
  function displayIncidents(link) {
    const d=link.current, names={hide:'页面隐藏',exit:'主动退出',timeout:'保亮回调超时',gap:'动画间断'};
    const valid=n=>Number.isSafeInteger(n) && n>=0;
    const delay=n=>n<1000?n+' 毫秒':n<10000?+(n/1000).toFixed(1)+' 秒':duration(Math.round(n/1000));
    const records=link.ack && Array.isArray(d.incidents)?d.incidents.slice(-6).reverse():[];
    const nodes=[];
    for(const e of records){
      if(!e || typeof e.kind!=='string' || !Object.hasOwn(names,e.kind) || !valid(e.offset_ms) || !valid(e.phase_ms))continue;
      const row=document.createElement('li'),when=document.createElement('span'),facts=document.createElement('div');
      const title=document.createElement('strong'),extra=document.createElement('p'),result=document.createElement('span');
      when.textContent=duration(Math.floor(e.offset_ms/1000));
      title.textContent=names[e.kind];
      const parts=['手环本段 '+duration(Math.floor(e.phase_ms/1000))];
      if(e.kind==='gap' && valid(e.gap_ms))parts.push('间隔 '+delay(e.gap_ms));
      if(e.kind==='hide'){
        if(valid(e.failed_ms) && e.failed_ms<=1000){
          parts.push('此前 '+e.failed_ms+' 毫秒保亮失败');
          if(Number.isInteger(e.code) && Math.abs(e.code)<=999999)parts.push('错误码 '+e.code);
        }
        if(valid(e.request_ms) && e.request_ms>=15000 && e.request_ms<=120000)parts.push(delay(e.request_ms)+'后请求重开');
      }
      extra.textContent=parts.join(' · ');
      facts.append(title,extra);
      const done=valid(e.new_frames_ms) && e.kind!=='exit';
      result.textContent=e.kind==='exit'?'已结束':done?delay(e.new_frames_ms)+'后确认新帧':'未确认新帧';
      result.className=e.kind==='exit'?'closed':done?'confirmed':'unconfirmed';
      row.append(when,facts,result);
      nodes.push(row);
    }
    $('incidents').replaceChildren(...nodes);
    $('incident-history').hidden=!nodes.length;
    put('incident-count',(link.active?'本次':'上次')+'联动 · 最近 '+nodes.length+' 条');
    put('check-missed',link.ack && valid(d.missed_callbacks)?d.missed_callbacks+' 次':'—');
  }
  function displayHealth(link){
    displayIncidents(link);
    displaySweep(link);
    const d=link.current, route=link.phone?'手机中转':d.route==='direct'?'电脑直连':'';
    const ends={not_returned:'等候 90 秒后结束',exit:'手环主动退出',input_closed:'已结束联动',cooldown:'短时间内再次隐藏',hide:'桌宠已隐藏',
      stale:'恢复窗口已过',hidden_again:'恢复后再次隐藏',no_new_frames:'未确认恢复后的新帧',
      error:'连接中断',lost_process:'联动进程意外中断'};
    const reason=Object.hasOwn(ends,d.end)?ends[d.end]:'联动已结束';
    const motion=link.recovering?(d.observe_only===true?'等待手环返回':'等待恢复回执'):link.away?link.title:!link.confirmed?'等待新回执':
      d.advancing===true?'动画帧在增长':'等待动画帧变化';
    put('link-motion',motion+(integer(d.receipt_age)!=='—'?' · 最近回执在 '+duration(d.receipt_age)+'前':''));
    const session=(link.active?'本次':'上次')+' · '+route;
    put('check-runtime',route?session+(link.ack?' · '+duration(d.observed_sec):' · 无回执'):'—');
    put('check-frames',link.active?motion:route?reason:'—');
    const currentRun=link.active&&link.confirmed&&d.advancing===true&&integer(d.frame_run_sec)!=='—';
    put('check-span',link.ack&&integer(d.longest_run_sec)!=='—'?
      (currentRun?'本段 '+duration(d.frame_run_sec)+' · ':'')+'最长 '+duration(d.longest_run_sec):'—');
    put('check-pauses',link.ack?'隐藏 '+integer(d.hides)+' 次 · 间断 '+integer(d.gaps)+' 次':'—');
    const volume=x=>{
      if(!link.ack||!x||![x.states,x.beats,x.first,x.missing].every(n=>integer(n)!=='—'))return '—';
      return '状态 '+x.states+' · 心跳 '+x.beats+' · 从序号 '+x.first+' 起'+(x.missing?'，缺 '+x.missing+' 条':'');
    };
    put('check-traffic',volume(d.traffic));
    put('check-last-traffic',integer(d.hides)!=='—'&&d.hides>0?volume(d.hide_traffic):'—');
    const changes=d.work_changes;
    put('check-work-changes',link.ack&&changes&&[changes.raw,changes.shown].every(n=>integer(n)!=='—')?
      '合并前 '+changes.raw+' 次 · 合并后 '+changes.shown+' 次':'—');
    const times=d.responses;
    const timed=link.ack && times && [times.count,times.recent_ms,times.max_ms].every(n=>integer(n)!=='—')
      && times.count>0 && times.recent_ms<=times.max_ms && times.max_ms<=8000;
    put('check-responses',timed?times.count+' 次 · 最近 '+times.recent_ms+' 毫秒 · 最慢 '+times.max_ms+' 毫秒':'—');
    const w=d.refresh_waits;
    const waitOK=link.ack && w && integer(w.count)!=='—' && w.count>0 &&
      integer(w.settle_ms)!=='—' && w.settle_ms<2500 && integer(w.next_ms)!=='—' && w.next_ms<20000;
    put('check-waits',waitOK?w.count+' 次 · 最近等待 '+w.settle_ms+' 毫秒，再过 '+w.next_ms+' 毫秒确认新帧':'—');
    const fails=d.failed_hides,delay=d.failed_hide_ms;
    const validFails=link.ack && integer(fails)!=='—' && integer(d.hides)!=='—' && fails<=d.hides;
    const lastDelay=fails>0 && integer(delay)!=='—' && delay<=1000?' · 最近一次隐藏前 '+delay+' 毫秒':'';
    put('check-hide-fail',validFails?fails+' 次'+lastDelay:'—');
    put('check-recovery',!link.ack?'—':d.observe_only===true?'自行返回 '+integer(d.returns)+' 次 · 无重开':
      '尝试 '+integer(d.reopen_attempts)+' 次 · 确认 '+integer(d.recoveries)+' 次');
    const reading=x=>d.route==='direct' && isBandSample(x)?x.percent+'% · '+charges[x.charge]:'';
    const sample=reading(d.power),before=reading(d.before_hide);
    const at=integer(d.power_age),prior=integer(d.before_hide?.seconds);
    put('check-power',sample?(link.active && at!=='—'?sample+' · '+duration(at)+'前':'上次采样 · '+sample):
      link.phone?'手机中转不采样':d.route==='direct'?'尚无采样':'—');
    put('check-hide-power',before && prior!=='—' && prior<=210?before+' · 隐藏前 '+duration(prior):'—');
    const readable=(v,seconds)=>integer(v)!=='—' && v<=255 && integer(seconds)!=='—' && seconds<=45;
    const saved=d.display_before_hide;
    put('check-level',link.active && readable(d.display_level,d.display_age)?
      d.display_level+' / 255 · '+(d.display_age===0?'刚刚':duration(d.display_age)+'前'):'—');
    put('check-hide-level',saved && readable(saved.value,saved.seconds)?
      saved.value+' / 255 · '+(saved.seconds===0?'隐藏时':('隐藏前 '+duration(saved.seconds))):'—');
  }
  function accept(data) {
    if(!data?.band || !data.voice || !data.dock) throw new Error('BAD_REPLY');
    const finished=data.band.link?.sync==='applied' && snapshot?.band?.link?.sync!=='applied';
    snapshot=data;
    if(busyBandId){
      const d=data.band.link;
      const event=data.band.devices?.some(x=>x.device_id===busyBandId && x.live_session===true);
      if((event && d?.route==='direct' && linkInfo().confirmed && d.reported_face) ||
         (data.band.resume?.connecting===true && selected===busyBandId))notice('');
    }
    receiveReleases(data);
    if(data.desktopUpdated===true && !desktopNotified){
      desktopNotified=true;
      notice('星眸已更新至 '+clean(data.appVersion,24)+'，旧版已备份。');
    }
    statusReadAt=Date.now();
    // Follow a verified library choice made while this page was open, even
    // when it came from the local client API. Never interrupt a different preview.
    const chosen=preferredPack(data.selected_pack);
    if(chosen && chosen!==face.selected && face.packs.some(p=>p.id===chosen)){
      const tracking=face.id===face.selected;
      face.selected=chosen;face.pending=null;
      if(tracking){
        face.id=chosen;
        each('.pack',(button)=>button.setAttribute('aria-pressed',
          String((button.lastElementChild || button.children[button.children.length-1])?.dataset.packId===chosen)));
        if(page==='faces' && !finished)void loadFrames();
      }
    }
    clearTimeout(sweepTimer);
    clearTimeout(smileTimer);
    // Use the remaining portion of this exact hangup, even if the wake
    // listener is already back and won't write again for twelve seconds.
    const left=data.voice.expression_ms;
    if(data.voice.fresh===true && data.voice.expression==='done' && Number.isInteger(left) && left>0 && left<=2800)
      smileTimer=setTimeout(()=>{
        if(snapshot!==data || document.hidden)return;
        if(page==='overview')updateDesk(linkInfo(),data.voice);
        if(autoRefresh() && !busy)requestLatest();
      },left);
    const testing=data.band.link?.sweep?.stage==='active';
    if(testing || !data.band.link?.running)sweepRequestedUntil=0;
    if(testing || Date.now()<sweepRequestedUntil)sweepTimer=setTimeout(()=>{
      if(!document.hidden && ['devices','diag','faces'].includes(page))void refresh();
    },1550);
    if(data.band.link?.running && data.band.link.route==='phone')checked.clear();
    const s=data.settings;
    lastPrefs=validWord(s?.keyword) && keys.includes(s?.key) && typeof s.autostart==='boolean'?s:null;
    if(lastPrefs && !dirty) setPrefs(lastPrefs);
    for (const id of checked.keys()) if(!getBand().devices.some(x=>x.device_id===id)) checked.delete(id);
    put('fresh','更新于 '+new Date(statusReadAt).toLocaleTimeString('zh-CN',{hour12:false}));
    draw();
    if(data.desktopStarting===true)reportDesktopRender();
    if(finished && page==='faces')void catalog(face.id).catch(failure);
  }
  function autoRefresh() {return !document.hidden && !$('recipe').open && !$('plugin-guide').open;}
  function requestLatest() {
    if(refreshing)refreshQueued=true;
    else void refresh();
  }
  async function refresh(manual=false) {
    if(refreshing || busy) return;
    const seq=++updateSequence;
    $('refresh').disabled=true;
    try {
      refreshing=send('status',{detail:true});
      const data=await refreshing;
      if(seq!==updateSequence) return;
      accept(data);
      if(manual)notice('状态已更新。');
    } catch(e) {
      if(seq!==updateSequence) return;
      if(e.message==='BUSY' && snapshot){
        put('fresh','更新中，显示上次状态');
        return;
      }
      if(manual || !snapshot)failure(e);
      put('fresh','状态暂不可用');
      snapshot=null;draw();
    } finally {
      refreshing=null;controls();
      if(refreshQueued){
        refreshQueued=false;
        if(!busy && autoRefresh())void refresh();
      }
    }
  }
  async function action(fn) {
    if(busy)return;
    ++updateSequence;busy=true;controls();notice('');
    try {await fn();}
    catch(e){failure(e);}
    finally{busy=false;controls();requestLatest();}
  }
  function command(id,fn) {$(id).addEventListener('click',()=>action(fn));}
  function clearPhones(){
    phoneIds=[];phonesListed=false;
    const picker=$('phone-choice');
    picker.replaceChildren(new Option('请选择手机',''));picker.value='';
  }
  $('phone-choice').addEventListener('change',controls);
  command('save-band-kit',async()=>{
    if(snapshot?.bandKit!==true)throw new Error('BAND_PACKAGE');
    const answer=await send('saveBandKit',{},180000);
    if(answer.saved!==true)throw new Error('BAND_PACKAGE');
    put('band-kit-note','已保存并校验星眸桌宠 '+petName(regularBuild)+'，尚未安装。首次安装需获得小米的安装权限。');
  });
  command('save-phone-kit',async()=>{
    if(snapshot?.phoneKit!==true)throw new Error('PHONE_PACKAGE');
    const answer=await send('savePhoneKit',{},180000);
    if(answer.saved!==true)throw new Error('PHONE_PACKAGE');
    put('phone-kit-note','已保存并校验星眸互联安装包。请自行传到 Android 手机，核对来源后安装。');
  });
  command('scan-phones',async()=>{
    if(!hasBridge() || linkInfo().active)return;
    clearPhones();
    const answer=await send('listPhones');
    if(!Array.isArray(answer.phones))throw new Error('BAD_REPLY');
    const rows=answer.phones.map(x=>({id:x?.phone_id,name:clean(x?.name,44)}))
      .filter(x=>typeof x.id==='string' && /^[a-f0-9]{16}$/.test(x.id) && x.name);
    for(const row of rows){
      if(rows.some(d=>d!==row && (d.id===row.id || d.name.toLowerCase()===row.name.toLowerCase())))continue;
      $('phone-choice').append(new Option(row.name,row.id));phoneIds.push(row.id);
    }
    phonesListed=true;draw();
  });
  command('link-phone',async()=>{
    if(linkInfo().active || !canLinkPhone())throw new Error('PHONE_UNKNOWN');
    const phone_id=$('phone-choice').value;
    const answer=await send('linkPhone',{phone_id,...returnOptions()},250000);
    if(answer.phone_link!==true)throw new Error('BAD_REPLY');
    checked.clear();clearPhones();
    notice('已与手机建立连接。请查看上方的手环运行回执。');
  });
  let newSpeakers=[],offerUntil=0;
  function selectedOffer(){
    if(Date.now()>=offerUntil)return null;
    return newSpeakers.find(x=>x.ticket && x.ticket===$('new-dock-choice').value);
  }
  function clearOffers(){
    newSpeakers=[];offerUntil=0;
    const picker=$('new-dock-choice');
    picker.replaceChildren(new Option('请核对尾号后选择',''));picker.value='';
  }
  function pairFailed(e){
    const code=e?.message;
    put('new-dock-note',typeof code==='string' && Object.hasOwn(errors,code)?errors[code]:errors.DOCK_PAIR_UNCERTAIN);
    throw e;
  }
  $('new-dock-choice').addEventListener('change',controls);
  command('find-new-dock',async()=>{
    if(snapshot?.voice?.running)throw new Error('STOP_FIRST');
    clearOffers();
    put('new-dock-note','正在查找附近可配对的蓝牙音箱，最长约一分钟。');
    try {
      const answer=await send('listNewSpeakers',{},75000);
      if(!Array.isArray(answer.choices)||answer.choices.length>32)throw new Error('BAD_REPLY');
      const titles={available:'可配对',paired:'已配对',duplicate:'尾号重复',incomplete:'信息不完整'};
      const rows=answer.choices.filter(x=>x && isSuffix(x.suffix) && typeof x.state==='string' && Object.hasOwn(titles,x.state));
      const picker=$('new-dock-choice');
      for(const row of rows){
        if(newSpeakers.some(x=>x.suffix===row.suffix))continue;
        let state=rows.filter(x=>x.suffix===row.suffix).length===1?row.state:'duplicate';
        if(state==='available' && (typeof row.ticket!=='string'||!/^[a-f0-9]{32}$/.test(row.ticket)||
            rows.filter(x=>x.ticket===row.ticket).length!==1))state='incomplete';
        const ticket=state==='available'?row.ticket:'';
        const option=new Option('桌搭 '+row.suffix+' · '+titles[state],ticket);
        option.disabled=!ticket;picker.append(option);newSpeakers.push({suffix:row.suffix,ticket});
      }
      picker.value='';
      if(newSpeakers.some(x=>x.ticket)){
        offerUntil=Date.now()+90000;
        put('new-dock-note','请在 90 秒内核对尾号并选择设备，再点「配对音箱」。');
      }else{
        put('new-dock-note',rows.length?'没有可以安全区分的新音箱。已配对的设备请用「查找已配对桌搭」。':'未找到可配对的桌搭。请检查蓝牙配对提示，或在 Windows 蓝牙设置添加音箱。');
      }
    }catch(e){clearOffers();pairFailed(e);}
  });
  command('pair-new-dock',async()=>{
    const choice=selectedOffer();
    clearOffers();
    if(!choice || snapshot?.voice?.running)pairFailed(new Error('DOCK_OFFER'));
    put('new-dock-note','请核对桌搭尾号，并按 Windows 提示完成配对。');
    try{
      const answer=await send('pairNewSpeaker',{ticket:choice.ticket},180000);
      if(answer.paired!==true || answer.suffix!==choice.suffix)throw new Error('DOCK_PAIR_UNCERTAIN');
      const shifted=answer.defaults!=='stable';
      const note=(shifted?'请先在 Windows 声音设置核对默认输入和输出。':'')+
        '桌搭 '+choice.suffix+' 已配对。等音频设备加载后，点「查找已配对桌搭」并选择它。';
      put('new-dock-note',note);notice(note,shifted);
      pairedDocks=[];dockScanned=false;
      $('dock-choice').replaceChildren(new Option('请选择设备尾号',''));$('dock-choice').value='';
    }catch(e){pairFailed(e?.message==='TIMEOUT'?new Error('DOCK_PAIR_UNCERTAIN'):e);}
  });
  $('dock-choice').addEventListener('change',controls);
  command('scan-docks',async()=>{
    pairedDocks=[];dockScanned=false;
    const picker=$('dock-choice');
    picker.replaceChildren(new Option('请选择设备尾号',''));picker.value='';
    const response=await send('listDocks');
    if(!Array.isArray(response.docks))throw new Error('BAD_REPLY');
    const rows=response.docks.filter(d=>d && isSuffix(d.suffix) && Object.hasOwn(dockText,d.state));
    for(const row of rows){
      if(pairedDocks.some(x=>x.suffix===row.suffix))continue;
      const state=rows.filter(x=>x.suffix===row.suffix).length>1?'duplicate':row.state;
      const option=new Option('桌搭 '+row.suffix+' · '+dockText[state],row.suffix);
      option.disabled=!['online','offline'].includes(state);
      picker.append(option);pairedDocks.push({suffix:row.suffix,state});
    }
    dockScanned=true;draw();
  });
  command('choose-dock',async()=>{
    const suffix=$('dock-choice').value;
    if(!canSelectDock() || snapshot?.voice?.bound || snapshot?.voice?.running)throw new Error('CHOOSE_DOCK');
    const result=await send('selectDock',{suffix},120000);
    if(result.suffix!==suffix)throw new Error('BAD_REPLY');
    $('dock-choice').value='';
    notice('已选择桌搭 '+suffix+'。可在 Dot 通话页继续绑定。');
  });
  let lastDockReview=null,dockReviewTimer=null;
  clearDockReview();
  function clearDockReview(){
    clearTimeout(dockReviewTimer);
    dockReviewTimer=lastDockReview=null;
    $('dock-history-result').hidden=true;
    $('dock-history-rows').replaceChildren();
    put('dock-history-title','');
  }
  function refreshDockReview(suffix){
    if(!lastDockReview)return;
    const left=lastDockReview.until-Date.now();
    if(lastDockReview.suffix!==suffix || left<=0 || left>60000)clearDockReview();
  }
  function describeDockHistory(r){
    const fallback={title:'无法核对完整记录。请结合当前音频状态判断。',rows:[]};
    const int=(n,hi)=>Number.isSafeInteger(n) && n>=0 && n<=hi;
    if(!Array.isArray(r?.episodes) || typeof r.limited!=='boolean' || !int(r.count,512))return fallback;
    if(r.result==='partial' && !r.limited && r.count===0 && !r.episodes.length && r.ports){
      const p=r.ports;
      const observed=describeDockHistory({result:'found',count:1,limited:false,episodes:[
        {first:p.first,age_s:p.age_s,spread_ms:p.spread_ms,usb_offset_s:p.usb_offset_s,back_ms:null}]});
      if(observed.rows.length!==1)return fallback;
      return {title:'检测到双向音频离线，缺少此前的上线记录。无法判断供电情况。',rows:[
        {...observed.rows[0],back:'时长未知',unresolved:false}]};
    }
    if(r.result==='none' && !r.count && !r.episodes.length && !r.limited)
      return {title:'未找到符合条件的断开记录。Windows 日志可能不完整。',rows:[]};
    if(r.result!=='found' || !r.count || r.episodes.length!==Math.min(3,r.count))return fallback;
    const rows=[],labels={mic:'麦克风先离线',speaker:'扬声器先离线',same:'同时离线'};
    let last=-1;
    for(const ep of r.episodes){
      if(!int(ep?.age_s,86400) || ep.age_s<last || !int(ep.spread_ms,2000) ||
          ep.before_s!==undefined && (!int(ep.before_s,86400-ep.age_s) || ep.before_s<2) ||
          typeof ep.first!=='string' || !Object.hasOwn(labels,ep.first) ||
          ep.back_ms!==null && !int(ep.back_ms,Math.min(86400000,(ep.age_s+1)*1000)))return fallback;
      const n=ep.age_s;
      last=n;
      const when=n<60?'1 分钟内':n<3600?Math.floor(n/60)+' 分钟前':Math.floor(n/3600)+' 小时前';
      const span=ep.back_ms;
      const prior=ep.before_s===undefined?'':'\n此前双向可用 '+duration(ep.before_s);
      const delta=ep.usb_offset_s;
      let usb='';
      if(!r.limited && !rows.length && Number.isSafeInteger(delta) && Math.abs(delta)<=600 &&
          delta<=n && (span===null || (delta+2)*1000<span)){
        const relative=Math.abs(delta)<=2?'约在同一时间':'约 '+Math.abs(delta)+' 秒'+(delta>0?'后':'前');
        usb='\n'+relative+'，同类 USB 接口移除';
      }
      rows.push({when,reason:labels[ep.first]+(ep.spread_ms?' · 相隔 '+displayInterval(ep.spread_ms):'')+prior+usb,
        back:span===null?'未见恢复记录':(span<60000?displayInterval(span):duration(Math.round(span/1000)))+'后恢复',
        unresolved:span===null});
    }
    return {title:'近 24 小时'+(r.limited?'至少 ':'共 ')+r.count+' 次双向音频断开'+(r.count>3?'，列出最近 3 次':''),rows};
  }
  command('dock-history',async()=>{
    const suffix=snapshot?.dock?.suffix;
    if(!isSuffix(suffix) || snapshot?.voice?.panel_only || inCallPhase(snapshot?.voice?.state))return;
    clearDockReview();
    const r=await send('dockHistory',{suffix});
    if(snapshot?.dock?.suffix!==suffix)return;
    const report=describeDockHistory(r);
    lastDockReview={until:Date.now()+60000,suffix};
    put('dock-history-title',report.title);
    for(const row of report.rows){
      const li=document.createElement('li');
      const when=document.createElement('span'),reason=document.createElement('span'),back=document.createElement('strong');
      when.textContent=row.when;reason.textContent=row.reason;back.textContent=row.back;
      if(row.unresolved)back.dataset.tone='warn';
      li.append(when,reason,back);
      $('dock-history-rows').append(li);
    }
    $('dock-history-result').hidden=false;
    if(page==='devices')$('dock-history-result').scrollIntoView?.({block:'nearest',behavior:'instant'});
    dockReviewTimer=setTimeout(clearDockReview,60000);
  });
  let lastBandReview=null;
  function clearBandReview(){
    lastBandReview=null;
    $('band-history-result').hidden=true;
    put('band-history-result','');
  }
  function renderBandReview(b,link){
    const present=!!b.dev && !link.active;
    $('history-controls').hidden=!present;
    if(!present || lastBandReview?.id!==b.dev?.device_id ||
       lastBandReview && (lastBandReview.until<=Date.now() || lastBandReview.until>Date.now()+60000)){
      clearBandReview();return;
    }
    const item=$('band-history-result');
    item.hidden=false;
    item.dataset.tone=lastBandReview.warning?'warn':'';
    put('band-history-result',lastBandReview.text);
  }
  function historySummary(r){
    const count=r?.failures, age=r?.age_s;
    if(r?.result==='recent' && Number.isInteger(count) && count>0 && count<=64 &&
       Number.isInteger(age) && age>=0 && age<=900 && typeof r.limited==='boolean'){
      const when=age===0?'检查时':('检查前 '+age+' 秒');
      return {warning:true,text:'检查前 15 分钟内，Windows 记录到蓝牙验证失败'+
        (r.limited?'至少 ':' ')+count+' 次，最近一次在'+when+'。先核对手环是否还连着原设备。'+
        '请保留原绑定，不要反复配对。这项记录无法说明桌宠隐藏的原因。'};
    }
    if(r?.result==='none' && count===0 && age===null && r.limited===false){
      return {warning:false,text:'检查前 15 分钟内未发现这只手环的蓝牙验证失败记录。仍需确认桌宠回执，不能仅凭这一项判断连接成功。'};
    }
    return {warning:true,text:'无法核对完整的蓝牙验证记录。请结合手环上的连接状态和桌宠回执判断。'};
  }
  command('band-history',async()=>{
    const id=getBand().dev?.device_id;
    if(!id || linkInfo().active)return;
    clearBandReview();
    const r=await send('bandHistory',{device_id:id});
    if(id!==getBand().dev?.device_id || linkInfo().active)return;
    lastBandReview={...historySummary(r),id,until:Date.now()+60000};
    renderBandReview(getBand(),linkInfo());
    if(page==='devices' && !$('band-history-result').hidden)
      $('band-history-result').scrollIntoView?.({block:'nearest',behavior:'instant'});
  });
  $('refresh').addEventListener('click',()=>refresh(true));
  $('device').addEventListener('change',()=>{selected=$('device').value;put('launch-state','打开指令需要单独授权。请看手环确认眼睛是否在动。');draw();});
  command('scan',async()=>{
    clearBandReview();
    scanChanges.clear();scanExpiry=0;emptyScan=false;draw();
    put('scan-label','查找中…');
    try {
      const result=await send('scan',{detail:true});
      const rows=result?.band?.devices;
      if(!Array.isArray(rows))throw new Error('BAD_REPLY');
      for(const d of rows){
        if(d && typeof d.device_id==='string' && d.device_id && ['new','updated'].includes(d.scan_change)){
          scanChanges.set(d.device_id,d.scan_change);
        }
      }
      scanExpiry=Date.now()+90000;
      emptyScan=!rows.length && !result.band.error;
      accept(result);
      if(result.band.error){notice('未能查找手环，请检查 Windows 蓝牙。',true);return;}
      notice(!rows.length?'经典蓝牙没有列出手环。可点「检查手环广播」，无需解绑。':
        scanChanges.size?'本轮新增或更新了 '+scanChanges.size+' 条手环记录。请核对目标设备。':
        'Windows 列出 '+rows.length+' 条手环记录，本轮未发现新增或更新。');
    } finally {put('scan-label','查找手环');}
  });
  async function bandAction(install,update=false,quick=false) {
    const b=getBand(), id=selected;
    const target=regularBuild;
    const link=linkInfo(),stable=update && !install;
    if(quick && (!stable || !canQuickUpgrade(b,link)))return;
    if(stable && !stableUpgrade(b,link))return;
    const pauseCurrent=stable && !!canPauseUpdate(b,link);
    if(!id || b.error || (!pauseCurrent && (b.dev?.connected || link.active)) ||
       (b.dev?.pending && (install || update)) || (install && (!b.auth || b.installed)))return;
    let answer;
    try { answer=await send(update?'updateBand':install?'installBand':'checkBand',{device_id:id,...(install?{}:returnOptions()),...(pauseCurrent?{pause_current:true}:{})},install || update?780000:300000); }
    catch(e) {
      if(e.message!=='CANCELLED' && e.message!=='BUSY') checked.delete(id);
      if((install || update) && e.message!=='CANCELLED' && $('install-next').dataset.sent==='true')
        petAfterTransfer(id,target,'unknown');
      draw(); throw e;
    } finally {
      if(install || update){$('install-meter').hidden=true;paintPetGuide(getBand(),linkInfo());}
    }
    const listed=install && answer.verification==='listed_after_transfer' && answer.installed_version===null;
    if((install || update) && (answer.installed!==true || answer.authenticated!==true ||
        answer.package!=='com.local.orbitpet' || answer.bundle_version!==target ||
        (!listed && (answer.verification!=='version_confirmed' || answer.installed_version!==target)))){
      checked.delete(id);petAfterTransfer(id,target,'unknown');draw();throw new Error('INSTALL_UNVERIFIED');
    }
    const auth=answer.authenticated===true;
    if(install || update)petAfterTransfer(id,target,listed?'listed':'verified');
    if(!install && !update && auth && answer.installed===false && petGuide?.id===id)petGuide=null;
    if(auth) checked.set(id,{authenticated:true,installed:answer.installed===true,version:bandVersion(answer.installed_version)});
    else checked.delete(id);
    draw();
    const started=auth && answer.link?.route==='direct' && answer.link.running===true;
    if(answer.save_error===true){notice((started?'已请求打开桌宠，':'手环验证通过，')+'但 Windows 无法保存此授权。下次需要再次输入。',true);return;}
    if(install || update){notice('');return;}
    if(started){notice('已请求打开桌宠，正在等手环回执。');return;}
    if(auth && answer.installed===false){notice('已验证授权。下一步可单独确认安装桌宠。');return;}
    notice(auth?'设备验证通过。':'请求已完成，请查看设备状态。');
  }
  command('forget-band',async()=>{
    const id=selected;
    if(!id || !getBand().dev?.saved || linkInfo().active)return;
    const response=await send('forgetBand',{device_id:id},300000);
    if(!response.forgotten)throw new Error('AUTH_STORE_FAILED');
    checked.delete(id);if(petGuide?.id===id)petGuide=null;scanChanges.clear();scanExpiry=0;
    notice('已清除此设备在本机保存的授权。手环上的配对和应用保持不变。');
  });
  command('pair-local',async()=>{
    const b=getBand(),id=selected;
    if(!canEnroll(b,linkInfo()))return;
    scanChanges.delete(id);checked.delete(id);
    put('pair-local-hint','请核对电脑上的确认窗口。手环若提示清空数据或解绑，请取消。');
    const answer=await send('pairLocalBand',{device_id:id},240000);
    if(answer.enrolled!==true || answer.authenticated!==true || answer.save_error){
      throw new Error('BIND_UNCERTAIN');
    }
    if(typeof answer.installed==='boolean'){
      checked.set(id,{authenticated:true,installed:answer.installed,version:bandVersion(answer.installed_version)});
    }
    draw();
    notice(answer.installed===false?'手环已验证，已在本机加密保存。可以单独确认安装桌宠。':
      answer.installed===true?'手环已验证，已找到桌宠。可以启动联动。':'本机授权已验证，请点「验证连接」检查桌宠。');
  });
  command('check-band',()=>bandAction(false));command('install',()=>bandAction(true));
  command('upgrade',()=>bandAction(false,true));
  command('quick-upgrade',()=>bandAction(false,true,true));
  $('observe-return').addEventListener('change',()=>returnMode(linkInfo()));
  async function startDirect(quick){
    const b=getBand(),id=selected,link=linkInfo();
    const restore=canResume(b);
    if(!id || b.error || (b.dev?.connected && !restore) || b.dev?.pending || link.active ||
       (quick || restore?!canQuickLink(b,link):!b.installed))return;
    let answer;
    try {answer=await send('linkBand',{device_id:id,...returnOptions()},300000);}
    catch(e){
      if(e.message==='BUSY')e.linkTarget=id;
      if(['NOT_INSTALLED','DEVICE_NOT_FOUND','DEVICE_CHANGED','AUTH_FAILED','AUTH_REJECTED','SAVED_AUTH_UNAVAILABLE'].includes(e.message)){
        checked.delete(id);draw();
      }
      throw e;
    }
    if(answer.authenticated===true && answer.installed===false){
      checked.set(id,{authenticated:true,installed:false,version:null});draw();
      notice('手环已验证，尚未安装桌宠。可在设备连接页确认安装。',true);return;
    }
    if(answer.authenticated===true && answer.installed===true && answer.link?.route==='direct' &&
       answer.link.running===true && ['LINKED','SENT','ACK'].includes(answer.link.state)){
      checked.set(id,{authenticated:true,installed:true,version:b.version});
    }
    if(answer.save_error===true){
      notice('手环验证通过，但 Windows 无法保存授权。请查看联动回执。',true);return;
    }
    if(answer.authenticated!==true || answer.installed!==true){
      notice('本次启动尚未确认。请先等联动状态更新，暂不重复连接。',true);return;
    }
    notice('已请求开始联动，等待手环回执。');
  }
  function canImportBand(b,link){
    return snapshot?.desktopOnly===true && !link.active && !b.error &&
      (!b.devices.length || (!!b.dev && !b.dev.connected && !b.dev.pending && !b.dev.saved && !b.auth));
  }
  function canUseAccount(b,link){
    return snapshot?.desktopOnly===true && !link.active && !b.error &&
      (!b.devices.length || (!!b.dev && !b.dev.saved && !b.dev.pending));
  }
  async function importFromOwner(account,review=false){
    const b=getBand();
    if(account?!canUseAccount(b,linkInfo()):!canImportBand(b,linkInfo()))return;
    const id=b.dev?.device_id || '';
    if(review && (!account || !b.dev?.connected || !id))return;
    const response=account?await send('ownerBand',{device_id:id,...(review?{review:true}:returnOptions())},480000):
      await send('importBand',{device_id:id,...returnOptions()},300000);
    if(account && response.account_match===true){
      notice('小米账号中有匹配的手环。本次只做核对，未改变连接或保存授权。');
      return;
    }
    if(response.authenticated!==true){notice('还未确认手环授权。请等待当前操作结束。',true);return;}
    const saved=typeof response.saved_target==='string' && /^[a-f0-9]{16}$/.test(response.saved_target) ? response.saved_target:'';
    const launched=response.link?.route==='direct' && response.link.running===true;
    const verified={authenticated:true,installed:response.installed===true,version:bandVersion(response.installed_version)};
    if(id && (!saved || saved===id) && typeof response.installed==='boolean')checked.set(id,verified);
    if(response.save_error===true){notice(launched?'已请求打开桌宠，但未保存授权。下次需要重新导入。':'已验证，但未保存。已存在的记录不会被覆盖。',true);return;}
    if(!id && saved){
      // Windows did not have a selectable row. Only attach the native check
      // to the very next unambiguous record created by this opt-in save.
      // Consume it now, never leave a pending result for a later scan.
      const fresh=await send('status',{detail:true});
      accept(fresh);
      const rows=fresh.band.devices;
      const match=fresh.desktopOnly===true && !fresh.band.error && Array.isArray(rows) && rows.length===1 &&
        rows[0]?.device_id===saved && rows[0].saved===true && rows[0].pending===false &&
        !(fresh.band.link?.running && fresh.band.link.route!=='direct') && typeof response.installed==='boolean';
      if(match){
        selected=lastTarget=saved;
        checked.set(saved,verified);
        draw();
      }else if(!launched){
        notice('已验证并保存。请核对设备列表，再选择这只手环验证连接。',true);
        return;
      }
    }
    if(launched)notice('已请求打开桌宠，正在等手环回执。');
    else if(!id && !saved)notice('验证成功，本次未保存。要继续安装或联动，请重新导入并勾选保存，或先查找手环。',true);
    else notice(response.installed===true?'已验证授权，手环上已有星眸桌宠。':'已验证授权。下一步可单独确认安装桌宠。');
  }
  command('owner-band',()=>importFromOwner(true));
  command('owner-review',()=>importFromOwner(true,true));
  command('import-band',()=>importFromOwner(false));
  command('home-resume',()=>canResume(getBand()) && startDirect(true));
  $('auto-band').addEventListener('change',()=>{
    const b=getBand(),resume=snapshot?.band?.resume,enabled=$('auto-band').checked;
    if(busy || !canResume(b) || !resume?.eligible || $('auto-band-row').hidden){controls();return;}
    return action(async()=>{
      await send('bandAuto',{device_id:b.dev.device_id,enabled});
      resume.enabled=enabled;resume.paused=false;
      if(enabled && !linkInfo().active && canQuickLink(b,linkInfo()))return startDirect(true);
      notice(enabled?'已开启自动联动。':'已关闭自动联动。当前连接保持不变。');
    });
  });
  command('quick-band',()=>startDirect(true));
  command('link-band',()=>startDirect(false));
  command('unlink-band',async()=>{
    if(!linkInfo().active)return;
    await send('unlinkBand');
    notice('已请求结束联动。');
  });
  command('test-faces',async()=>{
    if(!sweepReady(linkInfo()))return;
    await send('testFaces',{});
    sweepRequestedUntil=Date.now()+4200;
    notice('已请求轮测。你可以观察手环，收到新帧后会自动切换。');
  });
  command('cancel-faces',async()=>{
    if(linkInfo().current.sweep?.stage!=='active')return;
    await send('cancelFaces',{});
    sweepRequestedUntil=0;
    notice('已请求停止轮测。');
  });
  command('open-band',async()=>{
    if(!getBand().installed || !selected)return;
    const result=await send('openBand',{device_id:selected},240000);
    if(result.open_requested!==true) throw new Error('BAD_REPLY');
    const msg='已发送打开指令。请看手环确认，程序无法判断屏幕是否亮起。';
    put('launch-state',msg);notice(msg);
  });
  const inspectMessages={
    verified:'本次检查已确认昵称和通话入口。未拨号，尚未验证通话音频。',
    missing:'昵称匹配，但暂时没有找到唯一可用的通话入口。请在独立窗口核对通话按钮。',
    mismatch:'找到了通话入口，未确认昵称。请核对当前 Dot 与绑定时填写的昵称。',
    login:'页面要求登录。请停止待机后，在「绑定 Dot」窗口重新登录。',
    uncertain:'无法确认个人页面。请在「绑定 Dot」窗口检查账号和昵称。',
    invalid:'无法读取与这台桌搭匹配的绑定。请核对桌搭并重新绑定。',
    permission:'检测到保留的音视频权限，检查已在打开页面前停止。请停止待机，重新打开绑定窗口检查权限。',
    busy:'绑定或通话窗口正在使用。请关闭后重试。',
    certificate:'无法验证 chatgpt.com 的证书。请检查网络或代理，恢复后重试，无需重新绑定。',
    unavailable:'本次检查未完成。可检查网络和 WebView2 后再试。'
  };
  let checkedDot='',checkedUntil=0;
  function resetInspection(){checkedDot='';checkedUntil=0;}
  function inspection(voice,chosen){
    const ok=chosen && voice?.bound===true;
    if(!ok || checkedUntil && Date.now()>=checkedUntil)resetInspection();
    $('inspect-zone').hidden=!ok;
    const blocked=voice?.running && (voice?.state!=='DOCK_OFFLINE' || voice.panel_only===true);
    $('inspect-dot').disabled=!host || !ok || !!blocked || busy;
    put('inspect-result',checkedDot || (blocked?'请先停止待机，再单独检查绑定。':'在后台加载已绑定的 ChatGPT 页面，检查昵称和通话入口。不开麦、不拨号。'));
  }
  command('inspect-dot',async()=>{
    const v=snapshot?.voice;
    if(!v?.bound || v.running && (v.state!=='DOCK_OFFLINE' || v.panel_only))return;
    checkedDot='正在检查绑定的 Dot 页面，请稍候。';checkedUntil=0;
    put('inspect-result',checkedDot);
    try{
      const r=await send('inspectDot',{},42000);
      checkedDot=typeof r.check==='string' && Object.hasOwn(inspectMessages,r.check)?inspectMessages[r.check]:inspectMessages.unavailable;
      checkedUntil=Date.now()+120000;
    }catch(err){resetInspection();throw err;}
  });
  command('show-panel',async()=>{
    const result=await send('showControl');
    if(result.opened!==true)throw new Error('PANEL_BUSY');
    notice('已请求显示通话面板。请核对昵称后发起通话。');
  });
  for(const [id,method,msg] of [
    ['setup','setupDot','请在独立窗口打开自己的 Dot 并确认昵称。'],['start','start','已请求开启通话待机。'],
    ['reconnect','reconnect','已检查系统回连状态。请以输入和输出的最新检测结果为准。'],
    ['unbind','unbindDot','已解除这台电脑的 Dot 绑定。'],
    ['stop','stop','已请求停止待机。'],['hangup','hangup','已发出结束通话请求。'],
    ['export','exportDiagnostics','诊断报告已导出。']
  ]) command(id,async()=>{
    if(['setupDot','unbindDot','start'].includes(method))resetInspection();
    await send(method,{},120000);notice(msg);
  });
  function editPrefs(){
    wordFeedback='';
    const input=prefs();dirty=!!lastPrefs && [...new Set([...Object.keys(input),...Object.keys(lastPrefs)])].some(k=>input[k]!==lastPrefs[k]);controls();
  }
  for(const id of ['keyword','near-word','wake-level','key','autostart','auto-reconnect','follow-work','key-tone','long-reply-wait','quiet-standby']) $(id).addEventListener('change',editPrefs);
  for(const id of ['keyword','near-word']) $(id).addEventListener('input',editPrefs);
  $('discard').addEventListener('click',()=>{wordFeedback='';if(lastPrefs)setPrefs(lastPrefs);controls();});
  command('test-word',async()=>{
    const {keyword,nearWord,strictWake,sensitiveWake}=prefs();
    if(nearWord && (!validWord(nearWord) || keyword===nearWord))throw new Error('INVALID_NEAR_WORD');
    if(!validWord(keyword) || keyTestBlock(snapshot?.voice,snapshot?.dock,true))return;
    testingWord=keyword;wordFeedback='';wordAccepted=false;controls();
    put('word-result','正在准备桌搭麦克风，请等提示。');
    try{
      const trial={keyword};
      if(nearWord)trial.nearWord=nearWord;
      if(strictWake)trial.strictWake=true;
      if(sensitiveWake)trial.sensitiveWake=true;
      const result=await send('testWord',trial,29000);
      if(typeof result.detected!=='boolean')throw new Error('BAD_REPLY');
      wordAccepted=result.detected;
      if(result.detected)wordFeedback='已识别到「'+fmt(keyword)+'」。测试结束，未拨号。';
      else if(result.hint==='ENDING' && keyword.at(-1)===keyword.at(-2))
        wordFeedback='最后两个字没听清。可以按平时的语速再试一次。';
      else if(result.hint==='SIMILAR' && nearWord)
        wordFeedback='已拦下相近读音。若读的是唤醒词，先清空易混短语再试。';
      else wordFeedback='没有识别到「'+fmt(keyword)+'」。可以换个读法再试。';
      if(typeof result.alternate==='boolean'){
        const regular=(strictWake || sensitiveWake)?result.alternate:result.detected;
        const second=(strictWake || sensitiveWake)?result.detected:result.alternate;
        const heard=value=>value?'已识别':'未识别';
        const pair='本轮对比结果，标准'+heard(regular)+'，'+(sensitiveWake?'灵敏':'严格')+heard(second)+'。';
        wordFeedback=pair+(result.detected?'测试结束，未拨号。':
          result.hint==='ENDING' || (result.hint==='SIMILAR' && nearWord)?wordFeedback:
          result.alternate?'可换到另一种模式再试一次。':'请再试一次，读清每个字。');
      }
    }catch(err){
      wordFeedback=errors[err?.message] || '本次测试未完成。';
    }finally{testingWord=false;}
  });
  function cancelWord(){
    if(!testingWord)return;
    put('word-result','正在停止本机测试…');
    void send('cancelWord').catch(failure);
  }
  $('cancel-word').addEventListener('click',cancelWord);
  command('save',async()=>{
    const input=prefs();
    if(!validWord(input.keyword) || !keys.includes(input.key))throw new Error('INVALID_SETTINGS');
    if(input.nearWord && (!validWord(input.nearWord) || input.nearWord===input.keyword))throw new Error('INVALID_NEAR_WORD');
    if((input.autostart || ['call','toggle'].includes(input.key)) && !snapshot?.voice.bound) throw new Error('NOT_BOUND');
    const result=await send('settings',input);
    lastPrefs=result.settings || input;setPrefs(lastPrefs);
    notice(snapshot?.voice.running?'设置已保存，进入待机后自动应用。':'设置已保存。');
  });
  command('verify-desktop',async()=>{
    put('desktop-detail','尚无有效的文件校验结果。');
    const result=await send('verifyDesktop',{},60000);
    if(!Number.isSafeInteger(result.files)||result.files<3)throw new Error('BAD_REPLY');
    put('desktop-detail',result.files+' 个文件与本机清单一致。此检查不验证发布者身份。');
  });
  command('verify',async()=>{
    const actionName='verifyPackage',expected=regularBuild;
    put('package-title','星眸桌宠'); $('digest').hidden=true;
    put('package-detail','尚无有效校验结果。');
    const data=await send(actionName);
    if(data.package!=='com.local.orbitpet' || data.version!==expected || !/^[a-f0-9]{64}$/i.test(data.sha256) || !Number.isSafeInteger(data.size)) throw new Error('BAD_REPLY');
    put('package-title','星眸桌宠 · 本地校验通过');
    put('package-detail','星眸桌宠 · '+petName(data.version)+'   ·   '+(data.size/1024).toFixed(1)+' KiB');
    put('digest','SHA-256   '+data.sha256);$('digest').hidden=false;
  });
  function preferredPack(value){
    return typeof value==='string' && /^[a-z][a-z0-9-]{2,39}$/.test(value) && !/^(con|prn|aux|nul|com[0-9]|lpt[0-9])$/.test(value)?value:'';
  }
  const face={packs:[],id:'',selected:'',pending:null,state:'idle',images:[],times:[],index:0,
    animating:!window.matchMedia('(prefers-reduced-motion: reduce)').matches,timer:0,seq:0};
  function showFrame() {
    clearTimeout(face.timer);
    if(page!=='faces' || !face.images.length || document.hidden)return;
    $('preview-eyes').src=$('frame').src=face.images[face.index];$('preview-eyes').hidden=$('frame').hidden=false;$('frame-fallback').hidden=true;
    if(face.animating) face.timer=setTimeout(()=>{face.index=(face.index+1)%face.images.length;showFrame();},face.times[face.index]);
  }
  function playback() {
    const label=face.animating?'暂停动画':'播放动画';
    $('play').setAttribute('aria-label',label);$('play').title=label;
    $('play').replaceChildren(icon(face.animating?'pause':'play'));
    $('play').disabled=!face.images.length;
    showFrame();
  }
  function renderPacks() {
    const list=face.packs.map(pack=>{
      const btn=document.createElement('button');
      btn.className='pack';btn.setAttribute('aria-pressed',String(face.id===pack.id));
      const symbol=document.createElement('span');symbol.className='symbol';
      if(pack.builtin && Object.hasOwn(skins,pack.id)){
        const miniature=document.createElement('img');
        miniature.alt='';miniature.src=skins[pack.id]+'/idle-0.png';
        symbol.className='symbol portrait';symbol.append(miniature);
      }else symbol.append(icon('faces'));
      const name=document.createElement('span');name.className='grow';
      name.textContent=clean(pack.name,50)||pack.id;
      const source=document.createElement('small');
      source.textContent=pack.builtin?'内置':'导入'+(pack.author?' · '+clean(pack.author,42):'');
      name.append(source);btn.append(symbol,name);
      const current=document.createElement('span');current.className='badge';current.dataset.packId=pack.id;
      current.hidden=true;btn.append(current);
      btn.addEventListener('click',()=>{
        if(busy || btn.disabled)return;
        face.id=pack.id;
        each('.pack',x=>x.setAttribute('aria-pressed',String(x===btn)));
        controls();
        const cycle=linkInfo().current.sweep?.stage==='active' || Date.now()<sweepRequestedUntil;
        if(pack.builtin===true && Object.hasOwn(skins,pack.id) && (pack.id!==face.selected || cycle))
          void action(()=>applySelection(pack.id));
        else if(cycle)void action(async()=>{
          try{await send('cancelFaces');}catch(e){if(e.message!=='CHECK_FACE_LINK')throw e;}
          sweepRequestedUntil=0;
        });
        void loadFrames();
      });
      return btn;
    });
    $('packs').replaceChildren(...list);
    if(!list.length) put('packs','未发现可用表情包。');
    controls();
  }
  async function loadFrames() {
    const sequence=++face.seq;
    clearTimeout(face.timer);face.images=[];face.index=0;
    $('preview-eyes').hidden=$('frame').hidden=true;$('frame-fallback').hidden=false;$('play').disabled=true;
    put('frame-fallback',face.id?'正在读取表情':'请选择表情包');
    each('#states button',x=>{x.setAttribute('aria-pressed',String(x.dataset.state===face.state));x.disabled=!face.id;});
    if(!face.id)return;
    try {
      const reply=await send('frames',{id:face.id,state:face.state});
      if(sequence!==face.seq || page!=='faces')return;
      const animation=readAnimation(reply,face.state);
      face.images=animation.images;face.times=animation.times;playback();
    } catch(e) {
      if(sequence!==face.seq || page!=='faces')return;
      put('frame-fallback','预览不可用');failure(e);
    }
  }
  async function catalog(preferred) {
    const seq=++face.seq;
    const data=await send('catalog');
    if(seq!==face.seq || page!=='faces')return;
    if(!Array.isArray(data.packs))throw new Error('BAD_REPLY');
    face.packs=data.packs.filter(p=>p && typeof p.id==='string' && /^[a-z0-9][a-z0-9_-]{0,63}$/.test(p.id));
    face.selected=data.selected;
    face.id=[preferred,face.id,face.selected].find(id=>face.packs.some(p=>p.id===id)) || face.packs[0]?.id || '';
    renderPacks();await loadFrames();
  }
  for(const [state,title] of Object.entries(labels)) {
    const btn=document.createElement('button');
    btn.textContent=title;btn.dataset.state=state;btn.disabled=true;
    const meaning={idle:'未通话',thinking:'Dot 正在倾听',working:'Dot 正在回答',waiting:'正在接通 Dot',done:'通话正常结束',interrupted:'手环、桌搭或通话连接异常'};
    btn.title=title+' · '+meaning[state];
    btn.addEventListener('click',()=>{if(!busy){face.state=state;void loadFrames();}});
    $('states').append(btn);
    const test=document.createElement('button');
    test.className='secondary';test.textContent=title;test.disabled=true;
    test.addEventListener('click',()=>action(async()=>{
      if(!linkInfo().canSend)return;
      await send('sendFace',{state});
      notice('已提交「'+title+'」状态，约 6 秒后恢复自动跟随。请查看手环是否切换。');
    }));
    $('send-states').append(test);
  }
  $('play').addEventListener('click',()=>{face.animating=!face.animating;playback();});
  async function applySelection(id){
    const result=await send('choose',{id});
    if(result.selected!==id)throw new Error('BAD_REPLY');
    sweepRequestedUntil=0;
    face.selected=id;
    if(snapshot)snapshot.selected_pack=id;
    const link=linkInfo(),stock=Object.hasOwn(skins,id);
    face.pending=stock && link.active && link.current.version!==8 && !(needsExtendedPack(id) && !fullGallery(link.current.version))?{id,at:Date.now()}:null;
    controls();
    if(page==='overview')updateDesk(link,snapshot?.voice);
    if(!stock)notice('已设为电脑端表情。发送图片到手环需要单独确认。');
    else if(link.active && needsExtendedPack(id) && !fullGallery(link.current.version))
      notice('正在电脑预览「'+stockNames[id]+'」。升级桌宠后即可在手环直接切换。');
    else if(link.active && link.current.version===8)notice('已更换电脑预览。手环桌宠需升级后才能切换套装。');
    else if(!link.active)notice('已保存。下次联动时将发送到支持套装的手环桌宠。');
  }
  command('choose',()=>applySelection(face.id));
  command('send-pack',async()=>{
    const item=face.packs.find(x=>x.id===face.id);
    if(item?.builtin!==false || item.watch_ready!==true || !/^[a-f0-9]{64}$/.test(item.sha256||''))throw new Error('INVALID_PACK');
    const r=await send('syncPack',{id:item.id,sha256:item.sha256},180000);
    if(r.queued!==true)throw new Error('BAD_REPLY');
    notice('同步请求已交给直连进程。完整校验后手环才会尝试切换。');
  });
  command('cancel-pack',async()=>{
    await send('cancelSync');
    notice('已请求停止，请等待手环状态更新。');
  });
  command('import-pack',async()=>{
    const result=await send('importPack',{},180000);
    await catalog(result.pack?.id);notice('表情包已导入，可先预览六种状态。');
  });
  command('prompt',async()=>{
    const result=await send('prompt');
    if(typeof result.prompt!=='string' || !result.prompt || result.prompt.length>65536)throw new Error('BAD_REPLY');
    if(page!=='faces')return;
    showRecipe('用 Codex 创作表情包','复制提示词发给 Codex，生成 .orbitface 或 ZIP 表情包后回到表情库导入。','提示词',result.prompt,true);
  });
  const topicMarker='在这里填写角色、配色、性格和喜欢的动作';
  let recipeTemplate='',recipeRevision=0;
  function showRecipe(title,hint,label,value,themed=false){
    ++recipeRevision;
    recipeTemplate=themed&&value.includes(topicMarker)?value:'';
    $('recipe-theme-row').hidden=!recipeTemplate;
    $('recipe-theme').value='';
    put('recipe-title',title);put('recipe-help',hint);put('copy-recipe','复制'+label);
    $('copy-recipe').disabled=false;put('recipe-feedback','');
    $('recipe-text').setAttribute('aria-label',label);
    $('recipe-text').value=value;$('recipe').showModal();
  }
  $('recipe-theme').addEventListener('input',()=>{
    if(!recipeTemplate || !$('recipe').open)return;
    ++recipeRevision;
    const theme=$('recipe-theme').value.trim();
    $('recipe-text').value=theme?recipeTemplate.replace(topicMarker,()=>theme):recipeTemplate;
    $('copy-recipe').disabled=false;put('recipe-feedback','');
  });
  function selectRecipe(){$('recipe-text').focus();$('recipe-text').select();}
  $('copy-recipe').addEventListener('click',async e=>{
    if(!e?.isTrusted || !$('recipe').open || $('copy-recipe').disabled)return;
    const before=recipeRevision;
    const active=()=>before===recipeRevision && $('recipe').open;
    $('copy-recipe').disabled=true;
    try{
      await navigator.clipboard.writeText($('recipe-text').value);
      if(active())put('recipe-feedback','已复制，可粘贴到 Codex。');
    }catch{
      if(active()){selectRecipe();put('recipe-feedback','已全选，请按 Ctrl+C 复制。');}
    }finally{if(active())$('copy-recipe').disabled=false;}
  });
  $('recipe').addEventListener('close',()=>{
    if($('recipe').open)return;
    ++recipeRevision;recipeTemplate='';
    $('recipe-theme').value='';$('recipe-text').value='';put('recipe-feedback','');
  });
  const radioAdvice={
    READY:'蓝牙已开启 · 支持经典蓝牙',OFF:'蓝牙已关闭 · 请到蓝牙设置开启',
    DISABLED:'蓝牙受限 · 检查硬件开关或系统策略',NO_CLASSIC:'默认适配器不支持经典蓝牙',
    MISSING:'未发现默认蓝牙适配器',UNKNOWN:'蓝牙状态未确认'
  };
  const micAdvice={
    ALLOWED:'已允许本地唤醒使用麦克风',DENIED_USER:'未允许本地唤醒使用麦克风',
    DENIED_SYSTEM:'系统限制麦克风访问',PROMPT:'麦克风权限待你确认',UNKNOWN:'麦克风权限未确认'
  };
  let accessRevision=0, accessExpiry=null;
  function showAccess(id,value,text,success){
    const key=typeof value==='string' && Object.hasOwn(text,value)?value:'UNKNOWN';
    $(id).dataset.tone=key===success?'ok':key==='UNKNOWN'?'':'warn';
    put(id,text[key]);
  }
  function clearAccess(hint='检查默认蓝牙和本地唤醒程序的麦克风权限。'){
    ++accessRevision;
    clearTimeout(accessExpiry);accessExpiry=null;
    for(const id of ['guide-radio-check','guide-mic-check']){
      $(id).dataset.tone='';put(id,'');
    }
    put('guide-check-note',hint);
    put('guide-check','检查 Windows');
  }
  function openGuide(){
    clearAccess();
    put('guide-note','系统设置只在点击时打开。权限与默认设备由你确认。');
    $('setup-guide').showModal();
  }
  $('open-guide').addEventListener('click',openGuide);
  $('setup-guide').addEventListener('close',()=>{if(!$('setup-guide').open)clearAccess();});
  command('guide-check',async()=>{
    if(!$('setup-guide').open)return;
    clearAccess('正在查询系统状态，不打开麦克风。');
    const revision=accessRevision;
    put('guide-check','检查中…');
    let state;
    try{state=await send('checkAccess');}catch{state=null;}
    if(revision!==accessRevision||!$('setup-guide').open)return;
    showAccess('guide-radio-check',state?.radio,radioAdvice,'READY');
    showAccess('guide-mic-check',state?.mic,micAdvice,'ALLOWED');
    put('guide-check-note','仅限本次系统检查。通话窗口授权和实际收音需另行确认。');
    put('guide-check','重新检查');
    accessExpiry=setTimeout(()=>{
      if(revision===accessRevision && $('setup-guide').open)clearAccess('检查结果已过期，请重新检查。');
    },60000);
  });
  $('guide-close').addEventListener('click',()=>$('setup-guide').close());
  function jumpToSection(section){
    const target=$(section);
    if(!busy && $('notice').dataset.tone!=='warn')notice('');
    target.style.scrollMarginTop=(16+['band-confirm','notice','install-meter','open-pet'].reduce(
      (total,id)=>total+($(id).hidden?0:($(id).offsetHeight||0)+12),0))+'px';
    target.scrollIntoView({block:'start'});
  }
  function showPhoneBridge(){
    if(!hasBridge())return;
    const bridge=$('phone-bridge');
    bridge.open=true;
    bridge.querySelector?.('summary')?.focus?.({preventScroll:true});
    jumpToSection('phone-bridge');
  }
  for(const id of ['phone-from-direct','phone-from-auth']){
    $(id).addEventListener('click',showPhoneBridge);
  }
  for(const [id,target,section] of [['guide-dock','devices','audio-settings'],['guide-phone','devices','phone-bridge'],
      ['guide-direct','devices','direct-settings'],['guide-dot','voice'],['guide-keys','keys']]){
    $(id).addEventListener('click',()=>{
      $('setup-guide').close();show(target);
      if(section==='phone-bridge'){showPhoneBridge();return;}
      if(section)jumpToSection(section);
    });
  }
  // Only an explicit user gesture in the local shell can request these named
  // actions. The native host owns the destinations and rejects all arguments.
  for (const [id,method] of [['doc-bili','docTeaching'],['doc-home','docHomepage']]) {
    $(id).addEventListener('click',async event=>{
      if(!event?.isTrusted || $(id).disabled)return;
      $(id).disabled=true;
      try {
        if(!(await send(method,{},6000)).opened)throw new Error('NO_BROWSER');
      } catch {notice('无法打开链接，请检查 Windows 的默认浏览器设置。',true);}
      finally {$(id).disabled=false;}
    });
  }
  for(const [id,method] of [['guide-bt','settingsBluetooth'],['guide-mic','settingsMicrophone'],['guide-sound','settingsSound']]){
    command(id,async()=>{
      if(!$('setup-guide').open)return;
      try{
        clearAccess('完成系统设置后，请重新检查。');
        const response=await send(method);
        if(!response.opened)throw new Error('SETTINGS');
        put('guide-note','已请求打开系统设置。完成后回到这里核对设备状态。');
      }catch{put('guide-note','无法打开系统设置。请从 Windows 设置中打开相应页面。');}
    });
  }
  let pluginDirect=false,pluginRunning=false;
  function pluginButtons(){
    for(const id of ['plugin-apply','plugin-remove']){
      $(id).hidden=!pluginDirect;$(id).disabled=!pluginDirect||pluginRunning;
    }
    $('plugin-close').disabled=pluginRunning;
  }
  command('codex-plugin',async()=>{
    if(page!=='keys')return;
    const data=await send('codexPlugin');
    if(page!=='keys')return;
    if(typeof data.manual!=='string'||!data.manual.startsWith("codex plugin marketplace add '")||
       typeof data.direct!=='boolean')throw new Error('BAD_REPLY');
    pluginDirect=data.direct;
    $('plugin-script').value=data.manual;
    $('plugin-manual').open=!pluginDirect;
    put('plugin-feedback',pluginDirect?'已核验本机 Codex CLI。安装和移除前都会请你确认。':
        '未找到此版本核验过的 Codex CLI。可在本机手动安装，或返回查看手动配置。');
    pluginButtons();$('plugin-guide').showModal();
  });
  async function changePlugin(adding){
    if(!$('plugin-guide').open||!pluginDirect||pluginRunning||page!=='keys')return;
    pluginRunning=true;pluginButtons();
    put('plugin-feedback','请在本机确认操作。完成后会在这里显示结果。');
    try {
      const data=await send(adding?'codexPluginAdd':'codexPluginRemove',{},270000);
      if(data.installed!==adding)throw new Error('PLUGIN_COMMAND');
      put('plugin-feedback',adding?'已安装。请重启 Codex 并审阅工作事件，星眸不会代你批准。':
        '已确认移除本机插件与专用来源。请重启 Codex 使更改生效。');
    } catch(e) {
      put('plugin-feedback',Object.hasOwn(errors,e?.message)?errors[e.message]:errors.PLUGIN_COMMAND);
    } finally {pluginRunning=false;pluginButtons();}
  }
  command('plugin-apply',()=>changePlugin(true));
  command('plugin-remove',()=>changePlugin(false));
  $('plugin-close').addEventListener('click',()=>{if(!pluginRunning)$('plugin-guide').close();});
  $('plugin-guide').addEventListener('cancel',e=>{if(pluginRunning)e.preventDefault();});
  $('plugin-select').addEventListener('click',()=>{$('plugin-script').focus();$('plugin-script').select();});
  command('codex-config',async()=>{
    const data=await send('codexConfig');
    if(typeof data.toml!=='string'||!data.toml.startsWith('[mcp_servers.orbit_desk]'))throw new Error('BAD_REPLY');
    showRecipe('连接本机 Codex','这是本机专用的 TOML 示例。请按需合并进 Codex 的 config.toml，保留原设置，并在 /hooks 审核事件。此处不会修改任何配置。','配置',data.toml);
  });
  $('select-recipe').addEventListener('click',()=>{selectRecipe();put('recipe-feedback','已全选，请按 Ctrl+C 复制。');});
  $('close-recipe').addEventListener('click',()=>$('recipe').close());
  function show(name) {
    if(!Object.hasOwn(pages,name))return;
    if(name!=='keys'){cancelWord();cancelKey();}
    page=name;nearbyControls(); ++face.seq; clearTimeout(face.timer);
    for(const key of Object.keys(pages)) $(key).hidden=key!==name;
    each('[data-page]',btn=>{
      if(btn.dataset.page===name)btn.setAttribute('aria-current','page');else btn.removeAttribute('aria-current');
    });
    put('page-title',pages[name]); $('main').scrollTop=0;
    updateDesk(linkInfo(),snapshot?.voice,true);
    if(name==='faces') void catalog().catch(failure);
  }
  each('[data-page],[data-go]',btn=>btn.addEventListener('click',()=>{
    const next=btn.dataset.page || btn.dataset.go;
    if(next==='guide')return openGuide();
    show(next);
    if(page==='devices' && ['audio-settings','direct-settings','step-install','gesture-row'].includes(btn.dataset.section)){
      jumpToSection(btn.dataset.section);
      if(btn.dataset.section==='gesture-row')$('gesture-row').focus({preventScroll:true});
    }
  }));
  document.addEventListener('visibilitychange',()=>{
    if(document.hidden){clearTimeout(face.timer);clearTimeout(desk.timer);cancelWord();cancelKey();nearbyControls();}
    else {showFrame();updateDesk(linkInfo(),snapshot?.voice,true);requestLatest();}
  });
  initDesk();controls();void refresh();
  if(host) setInterval(()=>{
    if(page==='overview' && !document.hidden && Date.now()-statusReadAt>=15000)updateDesk(linkInfo(),null);
    if(autoRefresh())void refresh();
  },6000);
})();
