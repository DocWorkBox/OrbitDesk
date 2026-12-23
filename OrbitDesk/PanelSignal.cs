using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using System.Threading;
using System.Security.AccessControl;
using System.Security.Principal;

// Independent visibility requests for the panel and the desktop. No parameters or call authorization.
static class PanelSignal {
    static string PathFor(SecurityIdentifier user,bool desktop) {
#if ORBIT_TEST_SIGNAL
        return (desktop?@"Local\OrbitDesk.Tests.Desktop.":@"Local\OrbitDesk.Tests.Show.")+user.Value+"."+Environment.GetEnvironmentVariable("ORBIT_TEST_KEY");
#else
        return (desktop?@"Local\OrbitDesk.View.Desktop.1.":@"Local\OrbitDesk.View.CallPanel.1.")+user.Value;
#endif
    }
    public static EventWaitHandle Listen(){return ListenFor(false);}
    public static EventWaitHandle ListenDesktop(){return ListenFor(true);}
    static EventWaitHandle ListenFor(bool desktop){
        try{return Create(desktop);}
        catch(UnauthorizedAccessException){return null;}
        catch(System.Security.SecurityException){return null;}
        catch(System.IO.IOException){return null;}
        catch(WaitHandleCannotBeOpenedException){return null;}
    }
    static EventWaitHandle Create(bool desktop){
        using(var identity=WindowsIdentity.GetCurrent()){
            var sid=identity.User;
            var acl=new EventWaitHandleSecurity();
            acl.SetAccessRuleProtection(true,false);
            acl.AddAccessRule(new EventWaitHandleAccessRule(sid,EventWaitHandleRights.FullControl,AccessControlType.Allow));
            bool first;
            var gate=new EventWaitHandle(false,EventResetMode.AutoReset,PathFor(sid,desktop),out first,acl);
            if(first)return gate;
            gate.Dispose();
            return null;
        }
    }
    public static bool Show(){return Notify(false);}
    public static bool ShowDesktop(){return Notify(true);}
    static bool Notify(bool desktop){
        try{
            using(var who=WindowsIdentity.GetCurrent())
            using(var gate=EventWaitHandle.OpenExisting(PathFor(who.User,desktop),EventWaitHandleRights.Modify))
                return gate.Set();
        }catch(WaitHandleCannotBeOpenedException){return false;}
        catch(UnauthorizedAccessException){return false;}
        catch(System.Security.SecurityException){return false;}
        catch(System.IO.IOException){return false;}
    }
}

// Only restores the desktop that ships with this tray. Cannot send a call command.
sealed class DesktopEntry {
    readonly Action open;
    long previous=-1;
    public DesktopEntry(Action openDesktop){open=openDesktop;}
    public void Pressed(MouseButtons button,long now){
        if(button!=MouseButtons.Left)return;
        if(previous>=0 && now>=previous && now-previous<=SystemInformation.DoubleClickTime)return;
        previous=now;
        open();
    }
    public static ProcessStartInfo Command(string host,bool packaged){
        if(!packaged || String.IsNullOrWhiteSpace(host))return null;
        var path=new DirectoryInfo(host);
        foreach(string part in new[]{"webdot","_internal","engine"}){
            if(path==null || !String.Equals(path.Name,part,StringComparison.OrdinalIgnoreCase))return null;
            path=path.Parent;
        }
        if(path==null)return null;
        string exe=Path.Combine(path.FullName,"OrbitDesk.exe");
        if(!File.Exists(exe) || !File.Exists(Path.Combine(path.FullName,"OrbitDesk.package")))return null;
        var command=new ProcessStartInfo(exe){WorkingDirectory=path.FullName,UseShellExecute=false,
            CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Normal};
        // A caller launched by the packaged voice worker is a new UI, not a worker subprocess.
        command.EnvironmentVariables.Remove("ORBIT_PACKAGED");
        command.EnvironmentVariables["PYINSTALLER_RESET_ENVIRONMENT"]="1";
        return command;
    }
    [DllImport("user32.dll")]static extern bool AllowSetForegroundWindow(int processId);
    internal static void PermitExisting(string executable){
        try{
            int session,own;
            using(var p=Process.GetCurrentProcess()){session=p.SessionId;own=p.Id;}
            foreach(var proc in Process.GetProcessesByName("OrbitDesk")){
                using(proc)try{
                    if(proc.Id==own || proc.SessionId!=session || proc.MainWindowHandle==IntPtr.Zero)continue;
                    if(String.Equals(proc.MainModule.FileName,executable,StringComparison.OrdinalIgnoreCase))
                        AllowSetForegroundWindow(proc.Id);
                }catch(InvalidOperationException){}catch(System.ComponentModel.Win32Exception){}
            }
        }catch(Exception){/* The visibility request still works without foreground permission. */}
    }
    public static bool Open(string host){
        try{
            var cmd=Command(host,Environment.GetEnvironmentVariable("ORBIT_PACKAGED")=="1");
            if(cmd!=null)PermitExisting(cmd.FileName);
            if(PanelSignal.ShowDesktop())return true;
            if(cmd==null)return false;
            using(var child=Process.Start(cmd))return child!=null;
        }catch(Exception){return false;}
    }
    [DllImport("user32.dll")]static extern bool ShowWindow(IntPtr handle,int command);
    public static void Restore(Form owner){
        if(owner==null || owner.Disposing || owner.IsDisposed || !owner.IsHandleCreated)return;
        if(!owner.Visible)owner.Show();
        if(owner.WindowState==FormWindowState.Minimized)ShowWindow(owner.Handle,9); // SW_RESTORE
        // Focus a modal dialog if it is blocking the desktop. Do not accept or dismiss it.
        Form target=owner;
        while(!target.Enabled){
            var dialog=Array.Find(target.OwnedForms,f=>!f.IsDisposed && f.Visible && f.Modal);
            if(dialog==null)break;
            target=dialog;
        }
        if(!target.Enabled)return;
        if(target.WindowState==FormWindowState.Minimized)ShowWindow(target.Handle,9);
        if(target.WindowState==FormWindowState.Normal){
            var title=target.Bounds;title.Height=Math.Min(40,title.Height);
            if(!Array.Exists(Screen.AllScreens,s=>Rectangle.Intersect(s.WorkingArea,title).Width>=64)){
                var area=Screen.PrimaryScreen.WorkingArea;
                target.Location=new Point(area.Left+Math.Max(0,(area.Width-target.Width)/2),
                    area.Top+Math.Max(0,(area.Height-target.Height)/2));
            }
        }
        target.BringToFront();
        target.Activate();
    }
}
