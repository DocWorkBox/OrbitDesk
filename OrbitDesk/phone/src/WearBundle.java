package com.local.orbitpet;

import java.io.*;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** Only the pinned stable lab RPK, only a user-created document. No install intent. */
final class WearBundle {
    static final String FILE="orbitpet-v13.rpk";
    static final int LENGTH=1942186;
    static final String PIN="50bfc87cb170b5f88a1b3e179ec32c89601ee23d3948927882232118264e2d52";
    interface Target {OutputStream write()throws IOException;InputStream read()throws IOException;}
    private WearBundle(){}
    static void save(InputStream asset,Target destination)throws IOException{
        byte[] data=new byte[LENGTH];
        try(InputStream source=asset){verify(source,data);}
        try(OutputStream target=destination.write()){
            if(target==null)throw new IOException("unavailable");
            target.write(data);
            target.flush();
        }
        try(InputStream fresh=destination.read()){verify(fresh,data);}
    }
    private static void verify(InputStream source,byte[] buffer)throws IOException{
        if(source==null)throw new IOException("unavailable");
        int pos=0;
        while(pos<LENGTH){
            int got=source.read(buffer,pos,LENGTH-pos);
            if(got<=0)throw new IOException("incomplete");
            pos+=got;
        }
        if(source.read()!=-1)throw new IOException("oversize");
        try{
            byte[] sum=MessageDigest.getInstance("SHA-256").digest(buffer);
            StringBuilder hex=new StringBuilder(64);
            for(byte item:sum){
                hex.append(Character.forDigit((item>>4)&15,16));
                hex.append(Character.forDigit(item&15,16));
            }
            if(!PIN.contentEquals(hex))throw new IOException("unverified");
        }catch(NoSuchAlgorithmException e){throw new IOException("checksum",e);}
    }
}
