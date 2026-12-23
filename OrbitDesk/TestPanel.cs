#if ORBIT_TEST_SIGNAL
using System;
using System.Diagnostics;
using System.Windows.Forms;

public static class TestPanel {
    [STAThread] static int Main(string[] args){
        try { return Verify(args); }
        catch(Exception failure){Console.Error.WriteLine(failure.GetType().Name);return 11;}
    }
    static int Verify(string[] args){
        if(args.Length>0){
            if(args.Length!=1 || (args[0]!="--show-test" && args[0]!="--desk-test"))return 2;
            bool desktop=args[0]=="--desk-test";
            return !String.IsNullOrEmpty(Environment.GetEnvironmentVariable("ORBIT_TEST_KEY")) &&
                (desktop?PanelSignal.ShowDesktop():PanelSignal.Show())?0:3;
        }
        Environment.SetEnvironmentVariable("ORBIT_TEST_KEY",Guid.NewGuid().ToString("N"));
        if(PanelSignal.Show())return 4;
        if(PanelSignal.ShowDesktop())return 12;
        using(var desktop=PanelSignal.ListenDesktop())
        using(var gate=PanelSignal.Listen()){
            if(desktop==null || desktop.WaitOne(0))return 13;
            using(var duplicate=PanelSignal.ListenDesktop())if(duplicate!=null)return 14;
            if(gate==null || gate.WaitOne(0))return 5;
            using(var duplicate=PanelSignal.Listen())if(duplicate!=null)return 6;
            var setup=new ProcessStartInfo(Application.ExecutablePath,"--show-test"){
                UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden};
            using(var child=Process.Start(setup)){
                if(!child.WaitForExit(4000) || child.ExitCode!=0 || !gate.WaitOne(2000))return 7;
                if(gate.WaitOne(100) || desktop.WaitOne(0))return 8;
            }
            setup.Arguments="--desk-test";
            using(var child=Process.Start(setup)){
                if(!child.WaitForExit(4000) || child.ExitCode!=0 || !desktop.WaitOne(2000))return 15;
                if(gate.WaitOne(50) || desktop.WaitOne(50))return 16;
            }
        }
        if(PanelSignal.Show() || PanelSignal.ShowDesktop())return 9;
        int count=0;
        var clicks=new DesktopEntry(()=>count++);
        clicks.Pressed(MouseButtons.Right,0);
        clicks.Pressed(MouseButtons.Middle,10);
        if(count!=0)return 17;
        clicks.Pressed(MouseButtons.Left,20);
        if(count!=1)return 18;
        clicks.Pressed(MouseButtons.Left,75);
        if(count!=1)return 19;
        clicks.Pressed(MouseButtons.Left,2200);
        if(count!=2)return 20;
        var temp=System.IO.Path.Combine(System.IO.Path.GetTempPath(),"轨道 测试 "+Guid.NewGuid().ToString("N"));
        var host=System.IO.Path.Combine(temp,@"engine\_internal\webdot");
        var exe=System.IO.Path.Combine(temp,"OrbitDesk.exe");
        if(DesktopEntry.Command(temp,true)!=null || DesktopEntry.Command(host,false)!=null ||
           DesktopEntry.Command(host,true)!=null)return 21;
        System.IO.Directory.CreateDirectory(host);
        try{
            System.IO.File.WriteAllBytes(exe,new byte[0]);
            if(DesktopEntry.Command(host,true)!=null)return 22;
            System.IO.File.WriteAllBytes(System.IO.Path.Combine(temp,"OrbitDesk.package"),new byte[0]);
            var cmd=DesktopEntry.Command(host,true);
            if(cmd==null || cmd.FileName!=exe || cmd.WorkingDirectory!=temp || cmd.UseShellExecute ||
               cmd.Arguments!="" || cmd.WindowStyle!=ProcessWindowStyle.Normal)return 23;
            if(DesktopEntry.Command(host,false)!=null || DesktopEntry.Command(temp,true)!=null)return 24;
        }finally{
            foreach(string name in new[]{"OrbitDesk.exe","OrbitDesk.package"})System.IO.File.Delete(System.IO.Path.Combine(temp,name));
            System.IO.Directory.Delete(host);
            System.IO.Directory.Delete(System.IO.Path.Combine(temp,@"engine\_internal"));
            System.IO.Directory.Delete(System.IO.Path.Combine(temp,"engine"));
            System.IO.Directory.Delete(temp);
        }
        Console.WriteLine("OK DESKTOP separate event, one click, no double action, same bundle");
        if(!CallPanel.Test(null))return 10;
        Console.WriteLine("OK CONTROL_ONLY one notification, no dial, no service");
        return 0;
    }
}
#endif
