package com.local.orbitpet;

import android.annotation.SuppressLint;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothServerSocket;
import android.bluetooth.BluetoothSocket;
import android.content.Intent;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;

import com.xiaomi.xms.wearable.Wearable;
import com.xiaomi.xms.wearable.auth.Permission;
import com.xiaomi.xms.wearable.message.MessageApi;
import com.xiaomi.xms.wearable.node.Node;
import com.xiaomi.xms.wearable.node.NodeApi;
import com.xiaomi.xms.wearable.tasks.Task;

import org.json.JSONObject;
import java.io.BufferedInputStream;
import java.io.Closeable;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Iterator;
import java.util.Map;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** Session exists only after the owner picks both devices in MainActivity. */
@SuppressLint("MissingPermission")
public final class RelayService extends Service {
    static final String START="com.local.orbitpet.LINK", STOP="com.local.orbitpet.END";
    static final String CHANNEL="orbit_link";
    static volatile String state="尚未连接";
    static volatile int receipts;
    static volatile boolean live;
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ArrayBlockingQueue<String> replies=new ArrayBlockingQueue<>(32);
    private volatile BluetoothSocket client;
    private volatile BluetoothServerSocket server;
    private volatile boolean closed,allowReports;
    private volatile long expires;
    private volatile Exchange exchange;
    private Thread runner;
    private static long now(){return SystemClock.elapsedRealtime();}

    private static final class Problem extends IOException {
        Problem(String label){super(label);}
    }
    private static <T> T await(Task<T> task,String message)throws Problem {
        CountDownLatch latch=new CountDownLatch(1);
        AtomicReference<T> result=new AtomicReference<>();
        AtomicReference<Boolean> ok=new AtomicReference<>(false);
        task.addOnSuccessListener(v->{result.set(v);ok.set(true);latch.countDown();});
        task.addOnFailureListener(e->latch.countDown());
        try {
            if(latch.await(8,TimeUnit.SECONDS) && ok.get())return result.get();
        }catch(InterruptedException ex){Thread.currentThread().interrupt();}
        throw new Problem(message);
    }
    private static void release(Closeable what){
        if(what!=null)try{what.close();}catch(IOException ignored){}
    }
    private Notification banner(String label){
        int flags=PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT;
        PendingIntent activity=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),flags);
        PendingIntent end=PendingIntent.getService(this,1,new Intent(this,RelayService.class).setAction(STOP),flags);
        return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle("星眸互联").setContentText(label).setOngoing(true).setOnlyAlertOnce(true)
            .setCategory(Notification.CATEGORY_SERVICE).setContentIntent(activity)
            .addAction(new Notification.Action.Builder(null,"结束联动",end).build()).build();
    }
    private void show(String label){
        main.post(()->{
            if(closed || state.equals(label))return;
            state=label;
            try{getSystemService(NotificationManager.class).notify(42,banner(label));}
            catch(RuntimeException ignored){}
        });
    }
    private final Runnable watchdog=new Runnable(){
        @Override public void run(){
            if(closed)return;
            Exchange session=exchange;
            long stamp=now();
            if(session==null ? stamp>=expires : session.timedOut(expires,stamp)){
                end("等待超时，蓝牙会话已关闭");return;
            }
            main.postDelayed(this,1000);
        }
    };
    private void end(String label){
        if(Looper.myLooper()!=Looper.getMainLooper()){main.post(()->end(label));return;}
        if(closed)return;
        closed=true;allowReports=false;state=label;
        main.removeCallbacks(watchdog);
        BluetoothSocket c=client;BluetoothServerSocket s=server;
        if(runner!=null)runner.interrupt();
        new Thread(()->{release(c);release(s);},"orbit-close").start();
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        if(intent==null || STOP.equals(intent.getAction())){end("已结束联动");return START_NOT_STICKY;}
        if(live || closed)return START_NOT_STICKY;
        BluetoothDevice computer=intent.getParcelableExtra("computer");
        String node=intent.getStringExtra("node");
        if(!START.equals(intent.getAction()) || computer==null || node==null || node.length()>256 || node.isEmpty()){
            end("请从应用内选择设备");return START_NOT_STICKY;
        }
        try{
            NotificationChannel channel=new NotificationChannel(CHANNEL,"手环联动",NotificationManager.IMPORTANCE_LOW);
            channel.setSound(null,null);
            getSystemService(NotificationManager.class).createNotificationChannel(channel);
            startForeground(42,banner("正在检查手环授权"));
        }catch(RuntimeException denied){
            end("系统未允许蓝牙前台服务");return START_NOT_STICKY;
        }
        live=true;receipts=0;state="正在检查手环授权";expires=now()+32000;
        main.post(watchdog);
        runner=new Thread(()->relay(computer,node),"orbit-relay");runner.start();
        return START_NOT_STICKY;
    }
    @Override public void onTaskRemoved(Intent root){end("已结束联动");}
    @Override public void onDestroy(){
        if(!closed)end("已停止互联服务");
        live=false;
        super.onDestroy();
    }
    @Override public IBinder onBind(Intent intent){return null;}

    private void active()throws Problem{
        if(closed || Thread.currentThread().isInterrupted())throw new Problem("已结束联动");
    }
    private void incoming(byte[] bytes){
        if(!allowReports || closed || bytes==null || bytes.length>1024)return;
        try{
            String raw=new String(bytes,StandardCharsets.UTF_8);
            JSONObject d=new JSONObject(raw);
            Map<String,Object> fields=new HashMap<>();
            for(Iterator<String> it=d.keys();it.hasNext();){
                String key=it.next();fields.put(key,d.get(key));
            }
            String response=Wire.receipt(fields);
            if(response==null || closed || !allowReports)return;
            boolean keep=exchange.observe((String)fields.get("event"),((Number)fields.get("reason")).intValue(),now());
            if(!replies.offer(response)){end("电脑接收速度过慢，已断开");return;}
            if(++receipts==1)show("已收到手环回执，正在联动");
            if(!keep)allowReports=false;
        }catch(Exception ignored){}
    }
    private void replyLoop(OutputStream out){
        try{
            while(!closed){
                String msg=replies.take();
                if(closed)break;
                out.write((msg+"\n").getBytes(StandardCharsets.US_ASCII));out.flush();
                if(msg.contains("\"event\":\"exit\"")){end("手环已主动退出");break;}
            }
        }catch(InterruptedException stopped){Thread.currentThread().interrupt();}
        catch(IOException failure){end("与电脑的连接中断");}
    }

    private void relay(BluetoothDevice computer,String node){
        MessageApi messages=null;
        boolean attached=false;
        Thread sender=null;
        try{
            BluetoothAdapter bt=getSystemService(BluetoothManager.class).getAdapter();
            if(bt==null || !bt.isEnabled() || computer.getBondState()!=BluetoothDevice.BOND_BONDED)
                throw new Problem("请先在手机系统中和电脑完成蓝牙配对");
            final NodeApi nodes=Wearable.getNodeApi(this);
            boolean present=false;
            for(Node n:await(nodes.getConnectedNodes(),"无法读取小米运动健康设备")){
                if(n!=null && node.equals(n.id))present=true;
            }
            if(!present)throw new Problem("选择的手环已离线");
            if(!Boolean.TRUE.equals(await(Wearable.getAuthApi(this).checkPermission(node,Permission.DEVICE_MANAGER),"无法确认手环授权")))
                throw new Problem("请在手机上允许管理这只手环");
            if(!Boolean.TRUE.equals(await(nodes.isWearAppInstalled(node),"查询星眸桌宠失败")))
                throw new Problem("请先在手环上安装同签名的星眸桌宠");
            active();
            expires=now()+120000;
            server=bt.listenUsingRfcommWithServiceRecord("Orbit Desk",Wire.SERVICE);
            show("请在电脑端选择这部手机，等待两分钟");
            while(!closed && now()<expires){
                BluetoothSocket accepted=server.accept((int)Math.max(1,expires-now()));
                BluetoothDevice remote=accepted.getRemoteDevice();
                if(computer.equals(remote) && remote.getBondState()==BluetoothDevice.BOND_BONDED){
                    client=accepted;break;
                }
                release(accepted);
            }
            active();
            if(client==null)throw new Problem("没有收到所选电脑的连接");
            release(server);server=null;
            expires=now()+16000;
            final MessageApi api=Wearable.getMessageApi(this);
            messages=api;
            exchange=new Exchange(new Exchange.App(){
                public void open()throws IOException{
                    active();allowReports=true;
                    await(nodes.launchWearApp(node,Wire.PAGE),"未能打开手环上的桌宠");
                }
                public void send(String message)throws IOException{
                    active();
                    await(api.sendMessage(node,message.getBytes(StandardCharsets.UTF_8)),"发送表情失败");
                }
            });
            BufferedInputStream in=new BufferedInputStream(client.getInputStream(),192);
            OutputStream out=client.getOutputStream();
            String hello=exchange.accept(Wire.read(in),now());
            active();
            attached=true;
            await(api.addListener(node,(id,data)->{if(node.equals(id))incoming(data);}),"订阅手环回执失败");
            active();
            out.write((hello+"\n").getBytes(StandardCharsets.US_ASCII));out.flush();
            sender=new Thread(()->replyLoop(out),"orbit-receipts");sender.start();
            show("已连接电脑，等待手环回执");
            while(!closed){
                String text=Wire.read(in);active();
                long wait=exchange.delay(text,now());
                if(wait>0){
                    try{Thread.sleep(wait);}catch(InterruptedException ex){Thread.currentThread().interrupt();}
                    active();
                }
                if(!computer.equals(client.getRemoteDevice()) || computer.getBondState()!=BluetoothDevice.BOND_BONDED)
                    throw new Problem("电脑蓝牙配对已改变");
                expires=now()+43000;
                exchange.accept(text,now());
            }
        }catch(Problem failure){end(failure.getMessage());}
        catch(SecurityException denied){end("请在系统设置里允许附近设备权限");}
        catch(IOException failure){end("蓝牙会话已结束或等待超时");}
        catch(RuntimeException failure){end("互联服务暂不可用，请检查小米运动健康");}
        finally{
            allowReports=false;
            if(sender!=null)sender.interrupt();
            if(messages!=null && attached)try{messages.removeListener(node);}catch(RuntimeException ignored){}
            release(server);release(client);
        }
    }
}
