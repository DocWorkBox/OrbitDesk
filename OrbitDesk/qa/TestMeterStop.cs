// Exercise the real meter's cancellation signal with inert synthetic output.
// No endpoints, browser, accounts or COM are used by this entry point.
using System;
using System.Threading;

sealed class TestMeterStop {
    public static int Main(){
        if(!Console.IsInputRedirected || !Console.IsOutputRedirected)return 2;
        ManualResetEvent done=WebMeter.ParentStopSignal();
        if(done.WaitOne(0))return 3;
        Console.WriteLine("READY");Console.Out.Flush();
        for(int i=0;i<20;i++){
            if(done.WaitOne(250))return 0;
            Console.WriteLine("SAMPLE");Console.Out.Flush();
        }
        return 4;
    }
}
