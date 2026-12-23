package com.local.orbitpet;

/** In-memory return gate. A resume is a reason to refresh, never a login result. */
final class HealthHandoff {
    static final String CN="com.mi.health",GLOBAL="com.xiaomi.wearable";
    private boolean launched,away;

    boolean start(String requested,String resolved){
        if(launched || !(CN.equals(requested)||GLOBAL.equals(requested)) || !requested.equals(resolved))return false;
        launched=true;away=false;return true;
    }
    void cancel(){launched=false;away=false;}
    void paused(){if(launched)away=true;}
    boolean consumeReturn(){
        if(!launched || !away)return false;
        cancel();return true;
    }

    static boolean sameSelection(String id,String label,String[] ids,String[] labels){
        if(id==null || id.isEmpty() || label==null || label.isEmpty()
            || ids==null || labels==null || ids.length!=labels.length)return false;
        boolean found=false;
        for(int i=0;i<ids.length;i++){
            boolean sameId=id.equals(ids[i]),sameLabel=label.equals(labels[i]);
            if(sameId!=sameLabel || (sameId && found))return false;
            if(sameId)found=true;
        }
        return found;
    }
}
