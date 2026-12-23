// Synthetic topology and clock. No OS device is enumerated.
using System;
using System.Collections.Generic;
internal static class TestArrivals {
    static void Require(bool ok){if(!ok)throw new Exception("arrival result");}
    static long Run(long speaker,long mic, long locked,long stop,bool notify,bool flood,int expected){
        long now=0;
        int checks=0;
        Func<int,bool> awaitChange=ms=>{
            long to=now+ms;
            long next=flood?now+1:long.MaxValue;
            if(notify && speaker>now)next=Math.Min(next,speaker);
            if(notify && mic>now)next=Math.Min(next,mic);
            if(stop>now)next=Math.Min(next,stop);
            if(next<=to){now=next;return true;}
            now=to;return false;
        };
        int result=DockArrival.Wait(()=>now>=stop,()=>now<locked,()=>{
            ++checks;
            return now>=speaker && now>=mic;
        },()=>now,awaitChange,n=>now+=n);
        Require(result==expected && now<=45100 && checks<660);
        if(flood)Require(checks>1);
        return now;
    }
    public static int Main(){
        const long none=1000000;
        Require(Run(0,0,none,none,false,false,0)==0);
        Require(Run(0,1,0,none,true,false,6)==0);
        Require(Run(600,1200,none,850,true,false,5)<=960);
        Require(Run(1100,1800,none,none,true,false,0)<=1900);
        Require(Run(2200,950,none,none,true,false,0)<=2300);
        Require(Run(5,none,none,none,true,false,4)>=45000);
        Require(Run(none,5,none,none,true,false,4)>=45000);
        Require(Run(0,none,none,none,true,true,4)>=45000);
        Require(Run(300,350,none,none,false,false,0)==5000);
        Require(Run(200,200,none,200,true,false,5)<=300);
        Require(Run(200,200,200,none,true,false,6)<=300);
        int count=0;
        long old=0,fresh=0,worst=0;
        for(long t=10;t<5000;t+=10){
            long end=Run(t-5,t,none,none,true,false,0);
            Require(end>=t && end<=t+100);
            old+=5000-t;fresh+=end-t;worst=Math.Max(worst,end-t);count++;
        }
        Console.WriteLine("virtual arrivals={0} old_avg_ms={1} event_avg_ms={2} worst_ms={3}",count,old/count,fresh/count,worst);
        // Simulated split activation in both orders, with a range of stagger times.
        var values=new List<long>();
        long sum=0;
        foreach(long delay in new long[]{0,5,30,55,75,80,120,175,200,240,400,640,900,1250,1800,2500,3500,4900}){
            for(long first=10;first<5000;first+=10) {
                long last=first+delay;
                for(int direction=0;direction<2;direction++) {
                    long end=direction==0?Run(first,last,none,none,true,false,0)
                        :Run(last,first,none,none,true,false,0);
                    Require(end>=last && end-last<=75);
                    values.Add(end-last);sum+=end-last;
                }
            }
        }
        values.Sort();
        Console.WriteLine("staggered={0} avg_ms={1:F2} median_ms={2} p95_ms={3} max_ms={4}",
            values.Count,(double)sum/values.Count,values[values.Count/2],
            values[(values.Count*95-1)/100],values[values.Count-1]);
        using(var c=new DockArrival()){
            Require(!c.Changed.WaitOne(0));
            c.OnDeviceStateChanged(IntPtr.Zero,8);
            c.OnDeviceRemoved(IntPtr.Zero);
            c.OnPropertyValueChanged(IntPtr.Zero,default(ArrivalKey));
            c.OnDefaultDeviceChanged(0,0,IntPtr.Zero);
            Require(!c.Changed.WaitOne(0));
            c.OnDeviceAdded(IntPtr.Zero);
            Require(c.Changed.WaitOne(0));
            c.OnDeviceStateChanged(IntPtr.Zero,1);
            Require(c.Changed.WaitOne(0));
            c.Cancel();
            Require(c.Done && c.Changed.WaitOne(0));
        }
        var late=new DockArrival();late.Dispose();
        Require(late.OnDeviceAdded(IntPtr.Zero)==0);
        Console.WriteLine("PASS ordered pairs, no pair, registration gap, disarm, lock, lost events, storm, teardown");
        return 0;
    }
}
