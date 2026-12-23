package com.local.orbitpet;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothClass;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.content.ComponentName;
import android.content.ContentResolver;
import android.content.Intent;
import android.net.Uri;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;
import com.xiaomi.xms.wearable.Wearable;
import com.xiaomi.xms.wearable.auth.Permission;
import com.xiaomi.xms.wearable.node.Node;
import com.xiaomi.xms.wearable.tasks.Task;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

/** All choices are transient. No Bluetooth discovery, phone pairing or Internet permission. */
@SuppressLint("MissingPermission")
public final class MainActivity extends Activity {
    final Handler main=new Handler(Looper.getMainLooper());
    final List<BluetoothDevice> computers=new ArrayList<>();
    final List<Node> bands=new ArrayList<>();
    Spinner pc,band;
    Button health,find,start,stop,export;
    TextView status,count,detail,installNote,healthNote;
    final HealthHandoff handoff=new HealthHandoff();
    static final int SAVE_RPK=92;
    int ticket;
    boolean busy,starting;
    static final int GREEN=0xff115746,INK=0xff1c322c,BACK=0xfff7f8f4;

    int dp(float x){return Math.round(x*getResources().getDisplayMetrics().density);}
    GradientDrawable shape(int color,int radius){
        GradientDrawable g=new GradientDrawable();g.setColor(color);g.setCornerRadius(dp(radius));return g;
    }
    void add(LinearLayout parent,View child,int gap){
        LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);
        p.topMargin=dp(gap);parent.addView(child,p);
    }
    TextView text(LinearLayout parent,String s,int size,int color,boolean bold,int gap){
        TextView t=new TextView(this);
        t.setText(s);t.setTextSize(size);t.setTextColor(color);
        if(bold)t.setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        t.setLineSpacing(dp(3),1);add(parent,t,gap);return t;
    }
    LinearLayout card(LinearLayout parent,int color){
        LinearLayout p=new LinearLayout(this);
        p.setOrientation(LinearLayout.VERTICAL);p.setPadding(dp(19),dp(18),dp(19),dp(19));
        p.setBackground(shape(color,22));add(parent,p,16);return p;
    }
    Button button(LinearLayout parent,String title,boolean solid){
        Button b=new Button(this);
        b.setText(title);b.setTextSize(16);b.setAllCaps(false);
        b.setTextColor(solid?Color.WHITE:GREEN);b.setMinHeight(dp(48));
        b.setBackground(shape(solid?GREEN:0xffe4f2eb,14));b.setTypeface(Typeface.DEFAULT_BOLD);
        add(parent,b,14);return b;
    }
    Spinner picker(LinearLayout parent,String label){
        text(parent,label,15,INK,true,14);
        Spinner s=new Spinner(this);s.setContentDescription(label);
        s.setMinimumHeight(dp(46));add(parent,s,2);return s;
    }
    void choices(Spinner s,List<String> options,String placeholder){
        ArrayList<String> values=new ArrayList<>();values.add(placeholder);values.addAll(options);
        ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,values);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        s.setAdapter(adapter);s.setSelection(0);
    }
    static String name(String label){
        if(label==null)return "";
        return label.replaceAll("[\\p{Cntrl}\\u202A-\\u202E\\u2066-\\u2069]","").trim();
    }
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().setStatusBarColor(BACK);getWindow().setNavigationBarColor(BACK);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        ScrollView sc=new ScrollView(this);sc.setFillViewport(true);sc.setBackgroundColor(BACK);
        LinearLayout body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(18),dp(20),dp(18),dp(36));sc.addView(body);setContentView(sc);
        text(body,"ORBIT DESK    /    互联测试版",12,GREEN,true,0);
        text(body,"星眸互联",31,INK,true,5);
        LinearLayout state=card(body,0xffddf3e8);
        status=text(state,"尚未连接",19,GREEN,true,0);
        count=text(state,"本轮手环回执  0",14,GREEN,false,5);
        stop=button(state,"结束联动",true);
        stop.setOnClickListener(v->{stopService(new Intent(this,RelayService.class));starting=false;});
        LinearLayout login=card(body,Color.WHITE);
        text(login,"1　用小米账号连接手环",19,INK,true,0);
        text(login,"在手机的官方应用里登录原账号，确认小米手环 9 NFC 显示已连接，再回到这里。已连接可跳过。请保留原绑定。",14,0xff465d55,false,8);
        health=button(login,"打开小米运动健康",false);
        healthNote=text(login,"请使用官方渠道安装的应用。星眸不接收密码或验证码，只查找在线设备。",13,0xff49635a,false,8);
        health.setOnClickListener(v->chooseHealth());
        LinearLayout devices=card(body,Color.WHITE);
        text(devices,"2　选择手环和电脑",19,INK,true,0);
        text(devices,"手环须已安装星眸桌宠。请先将手机与 Windows 电脑在系统蓝牙中配对。",14,0xff465d55,false,8);
        find=button(devices,"查找已连接的手环和已配对电脑",false);
        band=picker(devices,"手环");pc=picker(devices,"电脑");
        choices(band,new ArrayList<>(),"请先查找手环");choices(pc,new ArrayList<>(),"请先查找电脑");
        detail=text(devices,"需要附近设备权限和小米设备管理授权。不会修改蓝牙配对。",14,0xff49635a,false,8);
        start=button(devices,"允许这台电脑连接",true);
        text(body,"联动期间只向指定手环发出打开桌宠或切换表情的请求，向电脑回传桌宠状态。通话由电脑和桌搭完成，手机不参与录音。",13,0xff5b7067,false,16);
        text(body,"保留互联通知可随时停止。结束应用或蓝牙断开后，请重新选择设备。",13,0xff5b7067,false,9);
        LinearLayout developer=card(body,Color.WHITE);
        text(developer,"还没有手环应用？",18,INK,true,0);
        text(developer,"仅限小米开发对接用户。小米运动健康须已提供「第三方应用」安装入口。已有星眸桌宠可跳过本步。",14,0xff465d55,false,8);
        export=button(developer,"保存手环 v13 测试包",false);
        installNote=text(developer,"只保存经过校验的 RPK。请选本机下载目录。此处无法直接安装手环应用。",13,0xff49635a,false,9);
        export.setOnClickListener(v->chooseRpk());
        find.setOnClickListener(v->permission());
        start.setOnClickListener(v->confirm());
        paint();
    }
    void allow(Button b,boolean enabled){b.setEnabled(enabled);b.setAlpha(enabled?1f:.48f);}
    void paint(){
        boolean running=RelayService.live;
        if(running)starting=false;
        status.setText(starting?"正在启动互联":RelayService.state);
        count.setText("本轮手环回执  "+RelayService.receipts);
        stop.setVisibility(running||starting?View.VISIBLE:View.GONE);
        boolean available=!running && !busy && !starting;
        allow(export,available);allow(health,available);
        allow(find,available);allow(start,available && !computers.isEmpty() && !bands.isEmpty());
        pc.setEnabled(available && !computers.isEmpty());band.setEnabled(available && !bands.isEmpty());
    }
    final Runnable poll=new Runnable(){
        public void run(){paint();main.postDelayed(this,800);}
    };
    @Override protected void onStart(){super.onStart();main.post(poll);}
    @Override protected void onPause(){handoff.paused();super.onPause();}
    @Override protected void onResume(){
        super.onResume();
        if(!handoff.consumeReturn() || busy || RelayService.live || starting)return;
        if(!canListDevices()){
            healthNote.setText("回到星眸后，请点下方「查找已连接的手环和已配对电脑」，由你允许附近设备权限。");
            return;
        }
        healthNote.setText("已返回星眸。请从下方的新列表选择设备。这里只列出当前在线的手环。");
        inspect();
    }
    @Override protected void onStop(){main.removeCallbacks(poll);super.onStop();}
    @Override protected void onDestroy(){ticket++;main.removeCallbacksAndMessages(null);super.onDestroy();}
    boolean canListDevices(){
        return Build.VERSION.SDK_INT<31 || checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT)==PackageManager.PERMISSION_GRANTED;
    }
    void clearChoices(){
        computers.clear();bands.clear();
        choices(band,new ArrayList<>(),"尚无手环");choices(pc,new ArrayList<>(),"尚无电脑");
    }
    ComponentName launcher(String target){
        try{
            Intent main=getPackageManager().getLaunchIntentForPackage(target);
            ComponentName component=main==null?null:main.getComponent();
            return component!=null && target.equals(component.getPackageName())?component:null;
        }catch(RuntimeException e){return null;}
    }
    void chooseHealth(){
        if(busy || RelayService.live || starting)return;
        clearChoices();paint();
        detail.setText("请在小米运动健康确认手环在线。切换账号后要重新选择设备。");
        boolean cn=launcher(HealthHandoff.CN)!=null,global=launcher(HealthHandoff.GLOBAL)!=null;
        if(cn && global){
            new AlertDialog.Builder(this).setTitle("你在哪个应用里绑定了手环？")
                .setItems(new String[]{"小米运动健康","Mi Fitness"},(dialog,index)->
                    openHealth(index==0?HealthHandoff.CN:HealthHandoff.GLOBAL))
                .setNegativeButton("取消",null).show();return;
        }
        if(cn || global){openHealth(cn?HealthHandoff.CN:HealthHandoff.GLOBAL);return;}
        healthNote.setText("找不到可打开的小米运动健康。请从官方渠道安装或手动打开，确认在线后回来点「查找」。");
    }
    void openHealth(String target){
        if(busy || RelayService.live || starting)return;
        ComponentName component=launcher(target);
        if(component==null || !handoff.start(target,component.getPackageName())){
            healthNote.setText("未能确认应用入口。请自行打开小米运动健康，回来后点「查找」。");return;
        }
        try{
            startActivity(Intent.makeMainActivity(component).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        }catch(RuntimeException error){
            handoff.cancel();
            healthNote.setText("系统未能打开小米运动健康。请手动打开，回来后点「查找」。");
        }
    }
    void chooseRpk(){
        if(busy || RelayService.live || starting)return;
        new AlertDialog.Builder(this)
            .setTitle("保存星眸桌宠 v13 开发测试包？")
            .setMessage("仅适用于获准测试的小米手环 9 NFC。请使用本人有权限的开发对接版小米运动健康。普通版本可能没有入口。\n\n本工具使用公开测试签名，不能证明来源。只保存本机开发包，不修改手环。若已装 v10、v12 或 v14，请保留原版本以免失去自定义表情。")
            .setNegativeButton("取消",null)
            .setPositiveButton("选择本机位置",(dialog,which)->{
                Intent intent=new Intent(Intent.ACTION_CREATE_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("application/octet-stream")
                    .putExtra(Intent.EXTRA_TITLE,WearBundle.FILE)
                    .putExtra(Intent.EXTRA_LOCAL_ONLY,true);
                try{startActivityForResult(intent,SAVE_RPK);}
                catch(RuntimeException unavailable){installNote.setText("无法打开系统文件选择器。");}
            }).show();
    }
    @Override protected void onActivityResult(int code,int result,Intent intent){
        super.onActivityResult(code,result,intent);
        if(code!=SAVE_RPK)return;
        final Uri file=intent==null?null:intent.getData();
        if(result!=RESULT_OK || file==null || !ContentResolver.SCHEME_CONTENT.equals(file.getScheme())){
            installNote.setText("已取消保存。");return;
        }
        if(busy || RelayService.live || starting){installNote.setText("当前正在连接，请稍后再试。");return;}
        final ContentResolver local=getContentResolver();
        final int current=++ticket;
        busy=true;paint();
        installNote.setText("正在保存并校验测试包…");
        new Thread(()->{
            boolean done=false;
            try{
                WearBundle.save(getAssets().open(WearBundle.FILE),new WearBundle.Target(){
                    public InputStream read()throws IOException{return local.openInputStream(file);}
                    public OutputStream write()throws IOException{return local.openOutputStream(file,"w");}
                });
                done=true;
            }catch(IOException|RuntimeException invalid){}
            final boolean verified=done;
            main.post(()->{
                if(isDestroyed() || current!=ticket)return;
                busy=false;paint();
                installNote.setText(verified?
                    "已保存并回读校验 v13。使用获准的开发对接版小米运动健康，进入「我的 → 关于 → Debug → 第三方应用」，从本地选择下载的 RPK。没有入口或出现卸载、解绑、重置提示时请停下。安装后从手环打开星眸桌宠。":
                    "文件未通过保存或回读校验，请勿使用该文件。请选择手机本机下载目录重试。");
            });
        },"orbit-document").start();
    }
    void permission(){
        ArrayList<String> requests=new ArrayList<>();
        if(!canListDevices())
            requests.add(Manifest.permission.BLUETOOTH_CONNECT);
        if(Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)
            requests.add(Manifest.permission.POST_NOTIFICATIONS);
        if(requests.isEmpty()){inspect();return;}
        requestPermissions(requests.toArray(new String[0]),7);
    }
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] results){
        super.onRequestPermissionsResult(code,permissions,results);
        if(code!=7)return;
        if(!canListDevices()){
            fail("未获得附近设备权限。请在手机系统设置中允许后再查找。");return;
        }
        inspect();
    }
    void fail(String label){ticket++;busy=false;detail.setText(label);paint();}
    interface Answer<T>{void accept(T data);}
    <T> void ask(Task<T> task,String reason,Answer<T> next){
        final int current=++ticket;
        busy=true;paint();
        main.postDelayed(()->{if(current==ticket && busy)fail(reason+"，请重试。");},25000);
        task.addOnSuccessListener(value->main.post(()->{
            if(current!=ticket || isDestroyed())return;
            try{next.accept(value);}catch(RuntimeException e){fail(reason);}
        })).addOnFailureListener(e->main.post(()->{if(current==ticket && !isDestroyed())fail(reason);}));
    }
    void inspect(){
        if(busy || RelayService.live || starting)return;
        clearChoices();
        healthNote.setText("星眸只查询当前已连接的设备。看不到手环时，请回小米运动健康确认账号和连接。");
        try{
            BluetoothAdapter adapter=getSystemService(BluetoothManager.class).getAdapter();
            if(adapter==null || !adapter.isEnabled()){fail("请先开启手机蓝牙。");return;}
            List<String> items=new ArrayList<>();
            HashSet<String> repeated=new HashSet<>();
            for(BluetoothDevice device:adapter.getBondedDevices()){
                BluetoothClass type=device.getBluetoothClass();
                if(type==null || type.getMajorDeviceClass()!=BluetoothClass.Device.Major.COMPUTER ||
                    device.getBondState()!=BluetoothDevice.BOND_BONDED)continue;
                String label=name(device.getName());
                if(label.isEmpty())continue;
                if(items.contains(label))repeated.add(label);
                computers.add(device);items.add(label);
            }
            for(int i=items.size()-1;i>=0;i--)if(repeated.contains(items.get(i))){items.remove(i);computers.remove(i);}
            choices(pc,items,"请选择已配对的电脑");
            detail.setText("正在向小米运动健康查询手环…");
            ask(Wearable.getNodeApi(this).getConnectedNodes(),"未能读取手环，请检查小米运动健康",list->{
                List<String> names=new ArrayList<>();HashSet<String> duplicate=new HashSet<>();
                for(Node node:list){
                    if(node==null || node.id==null || node.id.isEmpty())continue;
                    String label=name(node.name);if(label.isEmpty())continue;
                    if(names.contains(label))duplicate.add(label);
                    names.add(label);bands.add(node);
                }
                for(int j=names.size()-1;j>=0;j--)if(duplicate.contains(names.get(j))){names.remove(j);bands.remove(j);}
                choices(band,names,"请选择自己的手环 9 NFC");
                fail(bands.isEmpty()?"未找到名称可区分的在线手环，请打开小米运动健康确认。":
                    computers.isEmpty()?"未找到可区分的已配对电脑，请检查蓝牙配对和设备名称。":"请核对设备，授权后在电脑端开始联动。");
            });
        }catch(RuntimeException error){fail("未能读取设备。请核对附近设备权限和小米运动健康连接。");}
    }
    void confirm(){
        int a=band.getSelectedItemPosition()-1,b=pc.getSelectedItemPosition()-1;
        if(a<0 || b<0 || a>=bands.size() || b>=computers.size()){
            fail("请分别选择手环和电脑。");return;
        }
        final Node node=bands.get(a);final BluetoothDevice computer=computers.get(b);
        new AlertDialog.Builder(this).setTitle("只允许这台电脑控制星眸桌宠？")
            .setMessage("手环　"+band.getSelectedItem()+"\n电脑　"+pc.getSelectedItem()+
                "\n\n请核对手环 9 NFC 和电脑。星眸会请求小米设备管理权限，仅用于此桌宠。结束联动会关闭电脑连接，小米授权请在官方应用管理。")
            .setPositiveButton("确认并连接",(dialog,which)->recheck(node,computer))
            .setNegativeButton("取消",null).show();
    }
    void recheck(Node node,BluetoothDevice computer){
        if(busy || RelayService.live || starting)return;
        final String expectedId=node.id,expectedLabel=name(node.name);
        clearChoices();
        try{
            if(!canListDevices() || computer.getBondState()!=BluetoothDevice.BOND_BONDED){
                fail("附近设备权限或电脑配对已变更，请重新查找。");return;
            }
            detail.setText("正在复核当前在线的手环…");
            ask(Wearable.getNodeApi(this).getConnectedNodes(),"无法复核手环，请重新查找",nodes->{
                String[] ids=new String[nodes.size()],names=new String[nodes.size()];
                for(int i=0;i<nodes.size();i++){
                    Node current=nodes.get(i);if(current==null)continue;
                    ids[i]=current.id;names[i]=name(current.name);
                }
                if(!HealthHandoff.sameSelection(expectedId,expectedLabel,ids,names)
                    || !expectedId.equals(node.id) || !expectedLabel.equals(name(node.name))){
                    fail("所选手环已离线或记录发生变化，请重新查找。");return;
                }
                authorize(node,computer);
            });
        }catch(RuntimeException e){fail("未能复核已选设备，请重新查找。");}
    }
    void authorize(Node node,BluetoothDevice computer){
        try{
            detail.setText("正在核对手环授权…");
            ask(Wearable.getAuthApi(this).checkPermission(node.id,Permission.DEVICE_MANAGER),"无法检查手环权限",ok->{
                if(Boolean.TRUE.equals(ok)){checkInstalled(node,computer);return;}
                detail.setText("请在小米运动健康中确认这只手环的设备管理权限。");
                ask(Wearable.getAuthApi(this).requestPermission(node.id,Permission.DEVICE_MANAGER),"未获得设备管理授权",result->
                    ask(Wearable.getAuthApi(this).checkPermission(node.id,Permission.DEVICE_MANAGER),"授权检查未完成",allowed->{
                        if(Boolean.TRUE.equals(allowed))checkInstalled(node,computer);else fail("未授权，已停止连接。");
                    }));
            });
        }catch(RuntimeException e){fail("请在小米运动健康核对设备授权。");}
    }
    void checkInstalled(Node node,BluetoothDevice computer){
        detail.setText("正在确认所选手环已安装星眸桌宠…");
        ask(Wearable.getNodeApi(this).isWearAppInstalled(node.id),"无法确认星眸桌宠的安装状态",installed->{
            if(Boolean.TRUE.equals(installed))begin(node,computer);
            else fail("未检测到同签名的星眸桌宠，未开放电脑连接。已获开发权限的用户可查看下方的安装说明。");
        });
    }
    void begin(Node node,BluetoothDevice computer){
        if(isFinishing() || isDestroyed() || RelayService.live){fail("请返回主页面重新连接。");return;}
        busy=false;ticket++;starting=true;
        try{
            startForegroundService(new Intent(this,RelayService.class).setAction(RelayService.START)
                .putExtra("computer",computer).putExtra("node",node.id));
            detail.setText("请在 Windows 星眸桌搭的设备页展开「通过 Android 手机联动」，选择这部手机。");
            main.postDelayed(()->{starting=false;paint();},5000);
            paint();
        }catch(RuntimeException denied){starting=false;fail("系统未允许启动服务。请保持本应用在前台重试。");}
    }
}
