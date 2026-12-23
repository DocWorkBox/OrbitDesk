package com.local.orbitpet;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Map;

public final class WireTest {
    static int checks;
    static void check(boolean b){if(!b)throw new AssertionError("check "+(checks+1));checks++;}
    static ByteArrayInputStream input(String msg){return new ByteArrayInputStream(msg.getBytes(StandardCharsets.UTF_8));}
    static void bad(String msg)throws IOException{
        try{Wire.read(input(msg));throw new AssertionError("line accepted");}catch(IOException ok){checks++;}
    }
    static Map<String,Object> ack(int v){
        Map<String,Object> d=new HashMap<>();
        d.put("v",v);d.put("orbit","ack");d.put("state","idle");d.put("light","held");d.put("event","beat");
        d.put("phase",1);d.put("frames",50);d.put("seq",4);d.put("ok",9);d.put("fail",0);d.put("ms",3388L);
        d.put("prev",0);d.put("gap",0);d.put("pending",0);d.put("reason",0);
        if(v>=9)d.put("skin",2); if(v==10)d.put("assets",1);return d;
    }
    public static void main(String[] args)throws Exception{
        check(Wire.read(input("OPEN\nHELLO\n")).equals("OPEN"));
        bad("OPEN");bad("");bad("OPEN\r\n");bad("X\n".replace("X","你好"));
        bad(new String(new char[120]).replace('\0','a')+"\n");bad("hello\u0000world\n");
        check(Wire.hello("ORBIT/1 0123456789abcdef")!=null);
        check(Wire.hello("ORBIT/1 0123456789ABCDEF")==null);
        check(Wire.hello("ORBIT/1 0123456789abcdef extra")==null);
        for(String mode:new String[]{"idle","working","thinking","done","waiting","interrupted"}){
            String answer=Wire.payload("FACE "+mode+" -");
            check(answer.equals("{\"state\":\""+mode+"\"}"));
            for(int s=0;s<3;s++)check(Wire.payload("FACE "+mode+" "+s).equals("{\"state\":\""+mode+"\",\"skin\":"+s+"}"));
        }
        for(String bad:new String[]{"FACE idle 3","FACE done 3 foo","FACE waiting 1\n","AUDIO","DIAL","INSTALL","FACE __proto__ 0","FACE done 20","OPEN FOO","OPEN","FACE done  "})check(Wire.payload(bad)==null);
        for(int v:new int[]{8,9,10}){
            Map<String,Object> m=ack(v);m.put("body","NO_MESSAGE");m.put("mac","NO_ID");
            String reply=Wire.receipt(m);
            check(reply.startsWith("ACK {") && !reply.contains("NO_"));
            for(Object x:new Object[]{null,1.0,-1L,9007199254740992L,"4",true}){
                m.put("frames",x);check(Wire.receipt(m)==null);
            }
            m=ack(v);m.put("event","other");check(Wire.receipt(m)==null);
        }
        check(Wire.receipt(ack(7))==null);check(Wire.receipt(ack(11))==null);
        Map<String,Object> q=ack(9);q.put("skin",3);check(Wire.receipt(q)==null);
        q=ack(10);q.put("skin",3);check(Wire.receipt(q)==null);
        q.put("pack","deadbeef");check(Wire.receipt(q)!=null);
        q.put("pack","face.png");check(Wire.receipt(q)==null);
        for(int v=9;v<=10;v++)for(int offset:new int[]{2,4}){
            q=ack(v);q.put("build",v+offset);q.put("level",0);q.put("levelAge",500L);
            check(Wire.receipt(q).contains("\"build\":"+(v+offset)));
            check(Wire.receipt(q).contains("\"level\":0,\"levelAge\":500"));
            for(Object bad:new Object[]{-1,256,2.0,true,"4",null}){
                q.put("level",bad);check(!Wire.receipt(q).contains("\"level"));
            }
            q.put("level",255);q.put("levelAge",4000);check(!Wire.receipt(q).contains("\"level"));
            q.put("ms",85000L);q.put("levelAge",45001);check(!Wire.receipt(q).contains("\"level"));
            q.put("levelAge",0);q.put("build",v+3);
            check(!Wire.receipt(q).contains("\"build") && !Wire.receipt(q).contains("\"level"));
        }
        System.out.println("wire checks="+checks);
    }
}
