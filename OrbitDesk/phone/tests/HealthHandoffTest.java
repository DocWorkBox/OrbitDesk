package com.local.orbitpet;

public final class HealthHandoffTest {
    static void check(boolean ok){
        if(!ok)throw new AssertionError("Health handoff policy failed");
    }
    public static void main(String[] args){
        HealthHandoff gate=new HealthHandoff();
        String cn="com.mi.health",global="com.xiaomi.wearable";
        check(!gate.consumeReturn());
        gate.paused();check(!gate.consumeReturn());
        check(!gate.start(null,cn));
        check(!gate.start(cn,null));
        check(!gate.start(cn,global));
        check(!gate.start(global,cn));
        check(!gate.start("com.mi.health.fake","com.mi.health.fake"));
        check(!gate.start("com.mi.health ","com.mi.health "));
        check(!gate.start("com.mi.HEALTH","com.mi.HEALTH"));
        check(gate.start(cn,cn));
        check(!gate.start(global,global));
        check(!gate.consumeReturn());
        gate.paused();gate.paused();
        check(gate.consumeReturn());
        check(!gate.consumeReturn());
        gate.paused();check(!gate.consumeReturn());
        check(gate.start(global,global));
        gate.cancel();gate.paused();check(!gate.consumeReturn());
        check(gate.start(global,global));
        gate.paused();gate.cancel();check(!gate.consumeReturn());
        check(gate.start(cn,cn));gate.paused();check(gate.consumeReturn());
        check(HealthHandoff.sameSelection("watch","Band",new String[]{"watch","other"},new String[]{"Band","Other"}));
        check(!HealthHandoff.sameSelection("watch","Band",new String[]{"other"},new String[]{"Band"}));
        check(!HealthHandoff.sameSelection("watch","Band",new String[]{"watch"},new String[]{"Changed"}));
        check(!HealthHandoff.sameSelection("watch","Band",new String[]{"watch","other"},new String[]{"Band","Band"}));
        check(!HealthHandoff.sameSelection("watch","Band",new String[]{"watch","watch"},new String[]{"Band","Other"}));
        check(!HealthHandoff.sameSelection("watch","Band",new String[]{},new String[]{}));
        check(!HealthHandoff.sameSelection("watch","Band",new String[]{"watch"},new String[]{}));
        check(!HealthHandoff.sameSelection("",null,new String[]{""},new String[]{null}));
        System.out.println("Health handoff and selection checks passed");
    }
}
