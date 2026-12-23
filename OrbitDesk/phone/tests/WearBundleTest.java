package com.local.orbitpet;

import java.io.*;
import java.nio.file.*;
import java.util.Arrays;

/** No Android runtime required. Exercises the exact signed RPK. */
public final class WearBundleTest {
    static int assertions;
    static void check(boolean ok){if(!ok)throw new AssertionError();assertions++;}
    static final class Document implements WearBundle.Target {
        boolean opened,fail,corrupt,closed;
        ByteArrayOutputStream bytes=new ByteArrayOutputStream(){
            public void close(){closed=true;}
        };
        public OutputStream write()throws IOException{
            opened=true;
            if(fail)throw new IOException("test");
            return bytes;
        }
        public InputStream read(){
            if(!closed)throw new AssertionError("close output before verify");
            byte[] left=bytes.toByteArray();
            if(corrupt)left[0]^=1;
            return new ByteArrayInputStream(left);
        }
    }
    static void reject(byte[] candidate,Document doc,boolean opened) throws Exception{
        boolean failed=false;
        try{WearBundle.save(new ByteArrayInputStream(candidate),doc);}catch(IOException e){failed=true;}
        check(failed);check(doc.opened==opened);
    }
    public static void main(String[] args)throws Exception{
        byte[] data=Files.readAllBytes(Paths.get(args[0]));
        Document good=new Document();
        WearBundle.save(new ByteArrayInputStream(data){
            public int read(byte[] b,int off,int n){return super.read(b,off,Math.min(183,n));}
        },good);
        check(good.opened);check(good.closed);check(Arrays.equals(data,good.bytes.toByteArray()));
        byte[] change=data.clone();change[667]^=1;
        reject(change,new Document(),false);
        reject(new byte[0],new Document(),false);
        reject(Arrays.copyOf(data,data.length-1),new Document(),false);
        reject(Arrays.copyOf(data,data.length+1),new Document(),false);
        Document denied=new Document();denied.fail=true;reject(data,denied,true);
        Document writeLost=new Document();writeLost.corrupt=true;reject(data,writeLost,true);
        System.out.println("Verified wear bundle checks: "+assertions);
    }
}
