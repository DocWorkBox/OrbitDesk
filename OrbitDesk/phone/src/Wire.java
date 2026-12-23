package com.local.orbitpet;

import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.util.Map;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Direction-specific protocol. Only system-to-system commands are decoded here. */
final class Wire {
    static final UUID SERVICE=UUID.fromString("ba689ab0-8838-421c-a6d0-e0d300fa1824");
    static final String PAGE="/pages/Face";
    private static final Pattern HELLO=Pattern.compile("(ORBIT|OBSERVE)/1 ([a-f0-9]{16})");
    private static final String FACES="idle|thinking|working|waiting|done|interrupted";
    private static final Pattern COMMAND=Pattern.compile("FACE ("+FACES+") ([-012])");
    private static final String[] COUNTERS={"seq","frames","ms","gap","ok","fail","pending","phase","reason","prev"};
    private static final Pattern STATE=Pattern.compile(FACES);
    private static final Pattern EVENT=Pattern.compile("show|light|hide|state|beat|gap|exit|resume");
    private static final Pattern LIGHT=Pattern.compile("held|pending|failed|unsupported|released");
    private static final Pattern PACK=Pattern.compile("[0-9a-f]{8}");

    private Wire(){}
    static String read(InputStream in)throws IOException {
        StringBuilder b=new StringBuilder();
        for(;;){
            int value=in.read();
            if(value<0)throw new EOFException();
            if(value=='\n' && b.length()>0)return b.toString();
            if(value<32 || value>=127 || b.length()>=48)throw new IOException("FRAME");
            b.append((char)value);
        }
    }
    static String hello(String text){
        Matcher m=HELLO.matcher(text);
        if(!m.matches())return null;
        return ("OBSERVE".equals(m.group(1))?"OBSERVER ":"READY ")+m.group(2);
    }
    static String payload(String text){
        Matcher m=COMMAND.matcher(text);
        if(!m.matches())return null;
        String skin=m.group(2);
        return "{\"state\":\""+m.group(1)+"\""+("-".equals(skin)?"":",\"skin\":"+skin)+"}";
    }
    private static boolean good(Object value,Pattern filter){
        return value instanceof String && ((String)value).length()<20 && filter.matcher((String)value).matches();
    }
    private static long number(Object value){
        if(!(value instanceof Integer || value instanceof Long))return -1;
        long x=((Number)value).longValue();return x>=0 && x<=9007199254740991L?x:-1;
    }
    static String receipt(Map<String,Object> data){
        if(!"ack".equals(data.get("orbit")) || !good(data.get("event"),EVENT)
                || !good(data.get("state"),STATE) || !good(data.get("light"),LIGHT))return null;
        long v=number(data.get("v"));
        if(v<8 || v>10)return null;
        StringBuilder msg=new StringBuilder("ACK {\"orbit\":\"ack\",\"v\":").append(v);
        for(String name:new String[]{"event","state","light"})
            msg.append(",\"").append(name).append("\":\"").append(data.get(name)).append("\"");
        for(String name:COUNTERS){
            long value=number(data.get(name));if(value<0)return null;
            msg.append(",\"").append(name).append("\":").append(value);
        }
        if(v>=9) {
            long s=number(data.get("skin"));
            if(s<0 || s>(v==9?2:3))return null;
            msg.append(",\"skin\":").append(s);
            if(v==10){
                long assets=number(data.get("assets"));
                if(assets<0 || assets>1)return null;
                msg.append(",\"assets\":").append(assets);
                if(s==3){
                    if(assets==0 || !good(data.get("pack"),PACK))return null;
                    msg.append(",\"pack\":\"").append(data.get("pack")).append("\"");
                }
            }
        }
        long build=number(data.get("build"));
        if((v==9 && (build==11||build==13))||(v==10 && (build==12||build==14||build==15))){
            msg.append(",\"build\":").append(build);
            long level=number(data.get("level")),age=number(data.get("levelAge"));
            if(level>=0 && level<=255 && age>=0 && age<=45000 && age<=number(data.get("ms"))){
                msg.append(",\"level\":").append(level).append(",\"levelAge\":").append(age);
            }
        }
        return msg.append("}").toString();
    }
}
