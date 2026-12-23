package com.local.orbitpet;

import java.io.IOException;

public final class ExchangeTest {
    static int assertions;
    static void ok(boolean condition){if(!condition)throw new AssertionError(++assertions);assertions++;}
    static void denied(Exchange x,String line,long t){
        try{x.accept(line,t);throw new AssertionError("unexpectedly allowed "+line);}
        catch(IOException expected){assertions++;}
    }
    static class Fake implements Exchange.App {
        int opened=0,faces=0;
        String payload;
        boolean failing=false;
        @Override public void open()throws IOException{if(failing)throw new IOException();opened++;}
        @Override public void send(String message){faces++;payload=message;}
    }
    static Exchange prepare(Fake fake)throws IOException{
        Exchange x=new Exchange(fake);
        ok("READY ff00eedd997755bb".equals(x.accept("ORBIT/1 ff00eedd997755bb",100)));
        ok(x.accept("OPEN",120)==null);
        return x;
    }
    public static void main(String[] args)throws Exception{
        Fake f=new Fake();
        for(String line:new String[]{"OPEN","FACE idle -","INSTALL","CALL","ORBIT/1 old"}){
            Exchange x=new Exchange(f);denied(x,line,0);
        }
        ok(f.opened==0 && f.faces==0);
        Exchange x=prepare(f);
        ok(f.opened==1 && f.faces==0);
        ok(x.accept("FACE waiting 1",3000)==null && f.faces==1);
        ok(f.payload.equals("{\"state\":\"waiting\",\"skin\":1}"));
        denied(x,"OPEN",22000);
        denied(x,"FACE idle -",3040);
        denied(x,"INSTALL",5000);
        denied(x,"ORBIT/1 ff00eedd997755bb",11000);
        ok(!x.observe("exit",3,12345));
        denied(x,"OPEN",28000);denied(x,"FACE waiting -",14000);
        f=new Fake();x=prepare(f);
        x.observe("hide",1,12000);
        denied(x,"OPEN",13000);ok(x.accept("OPEN",27300)==null);
        ok(f.opened==2);
        x.observe("hide",1,40000);denied(x,"OPEN",55250);
        x.observe("hide",1,911000);denied(x,"OPEN",926100);
        x.observe("hide",1,992000);x.observe("beat",0,993500);denied(x,"OPEN",1007300);
        x.observe("hide",1,1010000);denied(x,"OPEN",1050000);
        x.observe("hide",3,1100000);denied(x,"OPEN",1115000);
        ok(f.opened==2);
        x=prepare(f);
        x.observe("hide",2,20000);denied(x,"OPEN",35200);
        ok(x.delay("FACE idle -",36000)==0);
        x.accept("FACE idle -",36000);
        ok(x.delay("FACE working 2",36020)==100);
        ok(x.delay("FACE done 3",36020)==0);
        ok(x.delay("OPEN",36020)==0);
        ok(x.delay("FACE done 2",36122)==0);
        x.accept("FACE working 2",36120);
        f.failing=true;Exchange y=new Exchange(f);
        y.accept("ORBIT/1 ff00eedd997755bb",50);denied(y,"OPEN",100);
        denied(y,"FACE done -",900);
        f=new Fake();
        x=new Exchange(f);
        ok("OBSERVER ff00eedd997755bb".equals(x.accept("OBSERVE/1 ff00eedd997755bb",100)));
        ok(x.accept("OPEN",150)==null);
        ok(x.timedOut(50000,50000));
        ok(!x.timedOut(50000,49999));
        x.observe("hide",1,30000);
        ok(!x.timedOut(50000,110000));
        denied(x,"OPEN",46000);
        denied(x,"FACE idle -",48000);
        x.observe("resume",1,93000);
        x.observe("hide",1,93020);
        x.observe("resume",1,93300);
        ok(!x.timedOut(50000,97000));
        ok(x.timedOut(50000,130000));
        x.accept("FACE idle -",100000);
        ok(x.timedOut(102000,102001));
        x.observe("hide",1,250000);
        denied(x,"OPEN",265100);
        ok(!x.timedOut(270000,290000));
        ok(!x.observe("exit",3,291000));
        ok(x.timedOut(270000,291000));
        denied(x,"OPEN",292000);
        ok(f.opened==1 && f.faces==1);
        f=new Fake();x=prepare(f);
        x.observe("hide",1,45000);
        ok(x.timedOut(60000,60000));
        denied(new Exchange(f),"OBSERVE/1 FF00eedd997755bb",100);
        denied(new Exchange(f),"OBSERVE/1 ff00eedd997755bb extra",100);
        System.out.println("session checks="+assertions);
    }
}
