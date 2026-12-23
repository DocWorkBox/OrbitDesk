package com.local.orbitpet;

import java.io.IOException;

/** One explicitly started session, accepted from the elected bonded computer. */
final class Exchange {
    interface App {
        void open() throws IOException;
        void send(String message)throws IOException;
    }
    private final App app;
    private boolean greeted,opened,ended,observeOnly;
    // At most 90 s on the PC plus five seconds of local handoff slack.
    // A brief hide after resuming cannot extend this window.
    private long observingUntil=-1;
    synchronized boolean timedOut(long deadline,long now){
        return now>=deadline && (ended || now>=observingUntil);
    }
    private long lastSent=-1,hidden=-1,recovered=-1;

    Exchange(App app){this.app=app;}
    // RFCOMM can deliver two legitimate commands back to back after SDK latency.
    synchronized long delay(String command,long now){
        if(ended || !opened || lastSent<0 || Wire.payload(command)==null)return 0;
        return Math.max(0,Math.min(120,120-(now-lastSent)));
    }
    synchronized boolean observe(String event,int reason,long now){
        if(ended)return false;
        if("exit".equals(event) || reason==3){ended=true;hidden=-1;return false;}
        hidden="hide".equals(event) && reason==1 ? now : -1;
        if(observeOnly && opened && hidden>=0 && observingUntil<0)observingUntil=now+95000;
        return true;
    }

    String accept(String command,long now)throws IOException{
        String message;
        synchronized(this){
            if(ended)throw new IOException("EXIT");
            if(!greeted){
                String response=Wire.hello(command);
                if(response==null)throw new IOException("HELLO");
                observeOnly=response.startsWith("OBSERVER ");
                greeted=true;return response;
            }
            if("OPEN".equals(command)){
                if(opened){
                    if(observeOnly || hidden<0 || now-hidden<14500 || now-hidden>=22000 ||
                            (recovered>=0 && now-recovered<900000))throw new IOException("REOPEN");
                    recovered=now;
                }
                hidden=-1;
                message=null;
            }else{
                message=Wire.payload(command);
                if(!opened || message==null || (observeOnly && hidden>=0) || (lastSent>=0 && now-lastSent<120))
                    throw new IOException("FRAME");
                lastSent=now;
                observingUntil=-1;
            }
        }
        // Do not hold a monitor while the platform waits for a callback.
        if(message==null){
            app.open();
            synchronized(this){if(!ended)opened=true;}
        }else app.send(message);
        return null;
    }
}
