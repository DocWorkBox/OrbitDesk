// One short-lived, explicitly armed desk media session. No input streams,
// keyboard hooks, messages, device-default changes or remote player actions.
using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using Windows.Devices.Enumeration;
using Windows.Foundation;
using Windows.Media;
using Windows.Media.Control;
using Windows.Media.Core;
using Windows.Media.Devices;
using Windows.Media.Playback;
using Windows.Storage.Streams;

internal static class DockKeys {
    static readonly string Dock = DockTarget.Label;
    static volatile bool armed, lost, releasing;
    static bool returning,testing,idleRequested;
    static System.IO.Stream controlPipe;
    static readonly Stopwatch Clock = new Stopwatch();
    static readonly ConcurrentQueue<Tuple<long,bool>> Events = new ConcurrentQueue<Tuple<long,bool>>();
    static readonly AutoResetEvent Wake = new AutoResetEvent(false);
    static string reason = "CANCELLED";

    // stdin is a control lease. EOF, broken pipe or any data cancels the run.
    [DllImport("kernel32.dll")] static extern IntPtr GetStdHandle(int kind);
    [DllImport("kernel32.dll")] static extern bool PeekNamedPipe(IntPtr pipe,IntPtr buffer,uint length,IntPtr read,out uint available,IntPtr remaining);
    static bool Leased() {
        uint n;
        if(!PeekNamedPipe(GetStdHandle(-10),IntPtr.Zero,0,IntPtr.Zero,out n,IntPtr.Zero))return false;
        if(n==0)return true;
        // EOF always stops the helper. The only data byte on this private
        // pipe requests a silent, paused session after confirmed mic startup.
        if(n!=1 || testing || !armed || idleRequested)return false;
        if(controlPipe==null)controlPipe=Console.OpenStandardInput(1);
        if(controlPipe.ReadByte()!='I')return false;
        idleRequested=true;
        return true;
    }
    static void Write(string s) { Console.WriteLine(s); Console.Out.Flush(); }
    static bool Fail(string code) {reason=code;return false;}
    static bool Mine(string id) {
        return string.Equals(id,"DockKeys.exe",StringComparison.OrdinalIgnoreCase)
            || (id!=null && id.EndsWith(@"\DockKeys.exe",StringComparison.OrdinalIgnoreCase));
    }
    // One validated media command per lease, even if both Windows callbacks fire.
    // Ignore only the player startup echo, before the radio has settled.
    static bool acceptedPlay;
    sealed class Gate {
        bool closed;
        public string Advance(long t,bool key,bool safe,bool play=false) {
            if(closed)return null;
            if(!safe || t<0 || t>=1800000){closed=true;return "CANCEL";}
            if(!key || (play && t<800))return null;
            closed=true;
            return play?"START_PLAY":"START";
        }
    }
    [DllImport("Wtsapi32.dll",ExactSpelling=true)]
    static extern bool WTSQuerySessionInformationW(IntPtr server,uint session,int info,out IntPtr data,out uint bytes);
    [DllImport("Wtsapi32.dll",ExactSpelling=true)] static extern void WTSFreeMemory(IntPtr data);
    static bool SessionStateOk(int level,int state,int flags) {
        // Windows 11: level 1, WTSActive, WTS_SESSIONSTATE_UNLOCK.
        return level==1 && state==0 && flags==1;
    }
    static bool SafeSession() {
        IntPtr data=IntPtr.Zero;
        uint bytes;
        try {
            // WTSSessionInfoEx for our own session only. In the x64 SDK layout
            // the union starts at offset 8. Read level, state and lock flag only.
            return IntPtr.Size==8 && WTSQuerySessionInformationW(IntPtr.Zero,uint.MaxValue,25,out data,out bytes)
                && data!=IntPtr.Zero && bytes>=20 && SessionStateOk(Marshal.ReadInt32(data,0),
                   Marshal.ReadInt32(data,12),Marshal.ReadInt32(data,16));
        } finally { if(data!=IntPtr.Zero)WTSFreeMemory(data); }
    }
    static bool TestStandby() {
        var window=new Gate();
        var playback=new Gate();
        var expired=new Gate();
        var locked=new Gate();
        return window.Advance(0,true,true,true)==null
            && playback.Advance(799,true,true,true)==null
            && playback.Advance(800,true,true,true)=="START_PLAY"
            && playback.Advance(801,true,true)==null
            && window.Advance(90000,false,true)==null
            && window.Advance(1799999,true,true)=="START"
            && window.Advance(1799999,true,true)==null
            && expired.Advance(1800000,true,true)=="CANCEL"
            && expired.Advance(1800001,true,true)==null
            && locked.Advance(1000,true,false,true)=="CANCEL"
            && locked.Advance(1500,true,true)==null
            && new Gate().Advance(-1,true,true)=="CANCEL"
            && SessionStateOk(1,0,1) && !SessionStateOk(1,0,0)
            && !SessionStateOk(1,0,-1) && !SessionStateOk(2,0,1)
            && !SessionStateOk(1,4,1);
    }
    // The running speaker and input monitors keep their own independent lease.
    // While another player owns playback, don't create a player or issue commands.
    sealed class QuietWindow {
        bool required;
        long since=-1;
        public QuietWindow(bool resuming) {required=resuming;}
        public bool CanArm(long now,bool busy) {
            if(busy){required=true;since=-1;return false;}
            if(!required)return true;
            if(since<0 || now<since)since=now;
            return now-since>=2000;
        }
    }
    static bool OtherPlaying(GlobalSystemMediaTransportControlsSessionManager mgr) {
        return mgr.GetSessions().Any(s=>!Mine(s.SourceAppUserModelId) && Playing(s));
    }
    static bool BeforePlayer(GlobalSystemMediaTransportControlsSessionManager mgr) {
        var wait=Stopwatch.StartNew();
        var window=new QuietWindow(returning);
        bool told=false;
        while(wait.ElapsedMilliseconds<1800000) {
            if(!Leased())return Fail("PIPE");
            if(!SafeSession())return Fail("LOCKED_OR_UNKNOWN");
            if(window.CanArm(wait.ElapsedMilliseconds,OtherPlaying(mgr))) {
                Write("ARMING");
                return true;
            }
            if(testing)return Fail("BUSY");
            if(!told){Write("WAIT_MEDIA");told=true;}
            Thread.Sleep(425);
        }
        return Fail("EXPIRED");
    }
    static string TestEvent(long when,bool present,bool play) {
        if(when<0)return "TEST_LOST";
        if(when>=15000)return "TEST_TIMEOUT";
        return !present?null:(play?"TEST_PLAY":"TEST_PAUSE");
    }
    static string TestResult(string code) {
        switch(code){
            case "TEST_PAUSE":case "TEST_PLAY":case "TEST_TIMEOUT":return code;
            case "BUSY":case "ALREADY_ARMED":return "TEST_BUSY";
            default:return "TEST_LOST";
        }
    }
    static bool CanResume(bool deskMode,bool ok,bool seenPress,bool disconnected,string code) {
        return deskMode && !ok && !seenPress && !disconnected && (code=="BUSY" || code=="EXPIRED");
    }
    static bool TestWindow() {
        var window=new QuietWindow(false);
        var retry=new QuietWindow(true);
        return TestEvent(5,false,false)==null && TestEvent(14999,true,false)=="TEST_PAUSE"
            && TestEvent(50,true,true)=="TEST_PLAY" && TestEvent(15000,true,false)=="TEST_TIMEOUT"
            && TestEvent(16000,false,false)=="TEST_TIMEOUT" && TestEvent(-1,true,false)=="TEST_LOST"
            && TestResult("BUSY")=="TEST_BUSY" && TestResult("ALREADY_ARMED")=="TEST_BUSY"
            && TestResult("START")=="TEST_LOST" && TestResult("TEST_PLAY")=="TEST_PLAY"
            && TestResult("TEST_PAUSE")=="TEST_PAUSE" && TestResult("TEST_TIMEOUT")=="TEST_TIMEOUT"
            && CanResume(true,false,false,false,"EXPIRED") && !CanResume(true,false,true,false,"EXPIRED")
            && CanResume(true,false,false,false,"BUSY") && !CanResume(true,true,false,false,"BUSY")
            && !CanResume(true,false,true,false,"BUSY") && !CanResume(true,false,false,true,"BUSY")
            && !CanResume(false,false,false,false,"BUSY") && !CanResume(true,false,false,false,"LOST")
            && !CanResume(true,false,false,false,"FOCUS") && !CanResume(true,false,false,false,"CLOSED")
            && window.CanArm(0,false) && !window.CanArm(1,true) && !window.CanArm(150,false)
            && !window.CanArm(2149,false) && window.CanArm(2150,false)
            && !window.CanArm(3000,true) && !window.CanArm(3400,false)
            && !window.CanArm(4850,true) && !window.CanArm(5000,false)
            && !window.CanArm(6800,false) && window.CanArm(7000,false)
            && !retry.CanArm(0,false) && !retry.CanArm(1999,false)
            && retry.CanArm(2000,false) && !retry.CanArm(2100,true)
            && !retry.CanArm(4500,true) && !retry.CanArm(4700,false);
    }
    static bool Test() {
        return TestWindow() && TestStandby() && CueTest() && DockTarget.TestLabels()
            && AcceptState(MediaPlaybackState.Paused,true,120)
            && !AcceptState(MediaPlaybackState.Paused,false,0)
            && !AcceptState(MediaPlaybackState.Paused,true,501)
            && !AcceptState(MediaPlaybackState.Paused,true,-1)
            && !AcceptState(MediaPlaybackState.Opening,true,12)
            && IdlePlayback(MediaPlaybackState.Paused,2000)
            && IdlePlayback(MediaPlaybackState.Playing,40)
            && !IdlePlayback(MediaPlaybackState.Playing,750)
            && !IdlePlayback(MediaPlaybackState.Paused,-1)
            && !IdlePlayback(MediaPlaybackState.Opening,30)
            && Mine("DockKeys.exe") && Mine(@"C:\test\DockKeys.exe")
            && !Mine("OtherDockKeys.exe") && !Mine(null);
    }
    static T Wait<T>(IAsyncOperation<T> op) {
        var t=op.AsTask();
        if(!t.Wait(5000))throw new TimeoutException();
        return t.Result;
    }
    static DeviceInformation[] Devices(string selector,bool capture) {
        const string container="System.Devices.ContainerId";
        var matches=Wait(DeviceInformation.FindAllAsync(selector,new[]{container}))
            .Where(x=>DockTarget.Matches(x.Name,Dock,capture)).ToArray();
        foreach(var d in matches){
            object key;
            Guid id;
            if(!d.Properties.TryGetValue(container,out key) || key==null ||
                !Guid.TryParse(key.ToString(),out id) || !DockTarget.Same(id))
                throw new InvalidOperationException("DOCK_CHANGED");
        }
        return matches;
    }
    static bool Playing(GlobalSystemMediaTransportControlsSession s) {
        var info=s.GetPlaybackInfo();
        return info==null || info.PlaybackStatus==GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing;
    }
    static bool Focus(GlobalSystemMediaTransportControlsSessionManager mgr) {
        var current=mgr.GetCurrentSession();
        if(current==null || !Mine(current.SourceAppUserModelId))return false;
        int mine=0;
        foreach(var s in mgr.GetSessions()) {
            if(Mine(s.SourceAppUserModelId))mine++;
            else if(Playing(s))return false;
        }
        return mine==1;
    }
    // A two-note confirmation on the pinned render endpoint. There is no
    // microphone, media-command registration or default output on this path.
    static byte[] ClickSamples(){
        const int rate=16000, n=3520;
        var data=new byte[2*n];
        for(int j=0;j<n;j++){
            double t=j/(double)rate-.013;
            double v=Note(t,740,.096)+.79*Note(t-.065,1108.73,.115);
            short q=(short)Math.Round(5700*v);
            data[2*j]=(byte)(q&255);data[2*j+1]=(byte)((q>>8)&255);
        }
        return data;
    }
    static double Note(double t,double hz,double length){
        if(t<0 || t>=length)return 0;
        var a=2*Math.PI*hz*t;
        double env=Math.Min(1,t/.009)*Math.Min(1,(length-t)/.028)*Math.Exp(-12*t);
        return env*(Math.Sin(a)+.09*Math.Sin(2*a)+.025*Math.Sin(3*a));
    }
    static bool CueTest(){
        var b=ClickSamples();int peak=0;double power=0;
        for(int i=0;i<b.Length;i+=2){
            int n=BitConverter.ToInt16(b,i);
            if((i<400 || i>b.Length-600) && n!=0)return false;
            peak=Math.Max(peak,Math.Abs(n));power+=(double)n*n;
        }
        return b.Length==7040 && peak>3600 && peak<10000 && power>1e9;
    }
    static bool Tone(){
        if(!Console.IsInputRedirected || !Console.IsOutputRedirected || !Leased() || !SafeSession())return false;
        string selector=MediaDevice.GetAudioRenderSelector();
        var devices=Devices(selector,false);
        if(devices.Length!=1 || !Leased())return false;
        var target=devices[0];
        var watch=Watch(selector,target.Id);
        try{
            using(var p=new MediaPlayer())
            using(var wave=Wave(16000,ClickSamples()))
            using(var source=MediaSource.CreateFromStream(wave,"audio/wav")){
                p.CommandManager.IsEnabled=false;
                p.AutoPlay=false;
                p.IsLoopingEnabled=false;
                p.AudioDevice=target;
                p.Source=source;
                int finished=0;
                p.MediaFailed+=(s,e)=>Lost();
                p.MediaEnded+=(s,e)=>Interlocked.Exchange(ref finished,1);
                if(!Leased() || !SafeSession() || lost || p.AudioDevice==null ||
                   !String.Equals(p.AudioDevice.Id,target.Id,StringComparison.OrdinalIgnoreCase))return false;
                var time=Stopwatch.StartNew();
                p.Play();
                try{
                    while(!lost && Leased() && time.ElapsedMilliseconds<=900){
                        if(p.AudioDevice==null || !String.Equals(p.AudioDevice.Id,target.Id,StringComparison.OrdinalIgnoreCase))return false;
                        if(Volatile.Read(ref finished)==1)return !lost;
                        Thread.Sleep(12);
                    }
                    return false;
                }finally{p.Pause();p.Source=null;}
            }
        }finally{releasing=true;StopWatcher(watch);}
    }
    static InMemoryRandomAccessStream Silence() {return Wave(8000,new byte[60*16000]);}
    static InMemoryRandomAccessStream Wave(uint rate,byte[] data) {
        var stream=new InMemoryRandomAccessStream();
        using(var w=new DataWriter(stream)){
            uint n=(uint)data.Length;
            w.ByteOrder=ByteOrder.LittleEndian;
            w.WriteString("RIFF");w.WriteUInt32(n+36);w.WriteString("WAVEfmt ");w.WriteUInt32(16);
            w.WriteUInt16(1);w.WriteUInt16(1);w.WriteUInt32(rate);w.WriteUInt32(rate*2);
            w.WriteUInt16(2);w.WriteUInt16(16);w.WriteString("data");w.WriteUInt32(n);w.WriteBytes(data);
            if(!w.StoreAsync().AsTask().Wait(3000))throw new TimeoutException();
            w.DetachStream();
        }
        stream.Seek(0);
        return stream;
    }
    static void Lost() {lost=true;Wake.Set();}
    static void Press(bool play) {if(armed){Events.Enqueue(Tuple.Create(Clock.ElapsedMilliseconds,play));Wake.Set();}}
    static DeviceWatcher Watch(string selector,string id) {
        var w=DeviceInformation.CreateWatcher(selector);
        w.Removed+=(s,e)=>{if(string.Equals(id,e.Id,StringComparison.OrdinalIgnoreCase))Lost();};
        w.Stopped+=(s,e)=>{if(!releasing)Lost();};
        w.Start();
        return w;
    }
    static void StopWatcher(DeviceWatcher w) {
        if(w!=null && (w.Status==DeviceWatcherStatus.Started || w.Status==DeviceWatcherStatus.EnumerationCompleted))w.Stop();
    }
    // Some media stacks pause the session before delivering the callback.
    // A state change alone must never count as a press.
    static bool AcceptState(MediaPlaybackState state,bool pause,long age) {
        return state==MediaPlaybackState.Playing ||
            (pause && age>=0 && age<=500 && state==MediaPlaybackState.Paused);
    }
    static bool Active(MediaPlayer p,string device,bool pause=false,long age=0) {
        return AcceptState(p.PlaybackSession.PlaybackState,pause,age)
            && p.AudioDevice!=null && string.Equals(p.AudioDevice.Id,device,StringComparison.OrdinalIgnoreCase);
    }
    static bool IdlePlayback(MediaPlaybackState state,long ms) {
        return ms>=0 && (state==MediaPlaybackState.Paused || (ms<750 && state==MediaPlaybackState.Playing));
    }
    static bool IdlePlayer(MediaPlayer player,string target,long ms) {
        var device=player.AudioDevice;
        return device!=null && String.Equals(device.Id,target,StringComparison.OrdinalIgnoreCase)
            && IdlePlayback(player.PlaybackSession.PlaybackState,ms);
    }
    static bool Run() {
        if(!Console.IsInputRedirected || !Console.IsOutputRedirected || !Leased())return Fail("PIPE");
        if(!SafeSession())return Fail("LOCKED_OR_UNKNOWN");
        var mgr=Wait(GlobalSystemMediaTransportControlsSessionManager.RequestAsync());
        if(!BeforePlayer(mgr))return false;
        var outputSelector=MediaDevice.GetAudioRenderSelector();
        var inputSelector=MediaDevice.GetAudioCaptureSelector();
        var outputs=Devices(outputSelector,false);
        var inputs=Devices(inputSelector,true);
        if(outputs.Length!=1 || inputs.Length!=1)return Fail("DEVICE");
        var sessions=mgr.GetSessions();
        if(sessions.Any(s=>Mine(s.SourceAppUserModelId)))return Fail("ALREADY_ARMED");
        if(sessions.Any(s=>Playing(s) || Mine(s.SourceAppUserModelId)))return Fail("BUSY");
        if(!Leased())return Fail("PIPE");
        var target=outputs[0];
        DeviceWatcher render=null, capture=null;
        try {
            render=Watch(outputSelector,target.Id);
            capture=Watch(inputSelector,inputs[0].Id);
            using(var p=new MediaPlayer())
            using(var silence=Silence())
            using(var source=MediaSource.CreateFromStream(silence,"audio/wav")){
                p.AudioDevice=target;
                p.MediaFailed+=(s,e)=>Lost();
                p.MediaEnded+=(s,e)=>Lost();
                // While rendered, Windows forwards Pause. With the microphone
                // open the dock may instead issue Play. Pause only our own
                // silent player once the mic has opened, and retire on either
                // actual command. A playback-state change is never an input.
                p.CommandManager.IsEnabled=false;
                var controls=p.SystemMediaTransportControls;
                controls.ButtonPressed+=(s,e)=>{
                    if(armed && e.Button==SystemMediaTransportControlsButton.Pause)Press(false);
                    else if(armed && e.Button==SystemMediaTransportControlsButton.Play)Press(true);
                };
                controls.IsPlayEnabled=true;
                controls.IsPauseEnabled=true;
                controls.IsEnabled=true;
                var display=controls.DisplayUpdater;
                display.Type=MediaPlaybackType.Music;
                display.MusicProperties.Title=testing?"星眸桌搭 · 测试按键":"星眸桌搭 · Dot 功能键";
                display.Update();
                p.Source=source;
                if(lost || !Leased())return Fail("CLOSED");
                if(!SafeSession())return Fail("LOCKED_OR_UNKNOWN");
                if(OtherPlaying(mgr))return Fail("BUSY");
                p.IsLoopingEnabled=true;
                p.Play();
                controls.PlaybackStatus=MediaPlaybackStatus.Playing;
                var acquiring=Stopwatch.StartNew();
                while(!lost && Leased() && acquiring.ElapsedMilliseconds<5500) {
                    if(!SafeSession())return Fail("LOCKED_OR_UNKNOWN");
                    if(OtherPlaying(mgr))return Fail("BUSY");
                    if(Active(p,target.Id) && Focus(mgr))break;
                    Thread.Sleep(acquiring.ElapsedMilliseconds<700?24:80);
                }
                if(lost || !Leased() || !Active(p,target.Id) || !Focus(mgr))return Fail("NO_FOCUS");
                if(!SafeSession())return Fail("LOCKED_OR_UNKNOWN");
                var gate=new Gate();
                bool held=false,reported=false;
                long changedAt=0;
                Clock.Restart();
                armed=true;
                Write("READY");
                try {
                    for(;;) {
                        Wake.WaitOne(120);
                        if(!Leased())return Fail("PIPE");
                        if(!SafeSession())return Fail("LOCKED_OR_UNKNOWN");
                        Tuple<long,bool> press;
                        bool key=Events.TryDequeue(out press);
                        long when=key?press.Item1:Clock.ElapsedMilliseconds;
                        bool pause=key && !press.Item2;
                        if(!testing && pause)Write("PAUSE_SEEN");
                        long age=Clock.ElapsedMilliseconds-when;
                        if(idleRequested && !held && !key){
                            if(lost || !Active(p,target.Id) || !Focus(mgr))return Fail(OtherPlaying(mgr)?"BUSY":"LOST");
                            held=true;
                            changedAt=Clock.ElapsedMilliseconds;
                            controls.PlaybackStatus=MediaPlaybackStatus.Paused;
                            p.Pause();
                        }
                        if(lost || !(held ? IdlePlayer(p,target.Id,Clock.ElapsedMilliseconds-changedAt) :
                            Active(p,target.Id,pause,age)))return Fail("LOST");
                        if(!Focus(mgr))return Fail(OtherPlaying(mgr)?"BUSY":"FOCUS");
                        if(held && !reported && p.PlaybackSession.PlaybackState==MediaPlaybackState.Paused){
                            Write("IDLE_READY");
                            reported=true;
                        }
                        if(key && (age<0 || age>500))return Fail("STALE");
                        if(testing){
                            string sample=TestEvent(when,key,key && press.Item2);
                            if(sample!=null)return Fail(sample);
                            continue;
                        }
                        if(!key && when>=1800000)return Fail("EXPIRED");
                        string msg=gate.Advance(when,key,!lost && Leased(),key && press.Item2);
                        if(msg==null && key && press.Item2)Write("PLAY_ONLY");
                        if(msg=="CANCEL")return Fail("TIMEOUT_OR_CLOSED");
                        if(msg=="START" || msg=="START_PLAY"){
                            acceptedPlay=msg=="START_PLAY";
                            controls.PlaybackStatus=acceptedPlay?MediaPlaybackStatus.Playing:MediaPlaybackStatus.Paused;
                            if(!SafeSession())return Fail("LOCKED_OR_UNKNOWN");
                            if(!Leased() || lost || !Focus(mgr) || OtherPlaying(mgr))return Fail("STANDBY_LOST");
                            return true;
                        }
                    }
                } finally {
                    armed=false;
                    controls.PlaybackStatus=MediaPlaybackStatus.Stopped;
                    controls.IsEnabled=false;
                    p.Pause();p.Source=null;
                }
            }
        } finally {releasing=true;StopWatcher(render);StopWatcher(capture);}
    }
    [MTAThread] static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--self-test"){
            bool pass=Test();Write(pass?"PASS":"FAIL");return pass?0:1;
        }
        if(args.Length==1 && args[0]=="--key-tone"){
            try{return DockTarget.Valid && Tone()?0:3;}catch{return 3;}
        }
        if(!DockTarget.Valid || args.Length!=1 || (args[0]!="--desk-key" && args[0]!="--desk-return" && args[0]!="--test-key"))return 2;
        testing=args[0]=="--test-key";
        returning=args[0]=="--desk-return";
        bool ok=false;
        try {
            bool owner;
            using(var mutex=new Mutex(true,@"Local\OrbitDesk_MediaKey_v1",out owner)) {
                if(!owner)Fail("ALREADY_ARMED");
                else try {ok=Run();}finally {mutex.ReleaseMutex();}
            }
            if(ok && !SafeSession())ok=Fail("LOCKED_OR_UNKNOWN");
        } catch(Exception ex){reason="ERROR_"+ex.HResult.ToString("X8");ok=false;}
        try {
            if(testing){
                Write(!ok && !lost && Leased() && SafeSession()?TestResult(reason):"TEST_LOST");
                return 0;
            }
            if(ok && !Leased())ok=Fail("PIPE");
            bool retry=CanResume(true,ok,false,lost,reason) && Leased() && SafeSession();
            Write(ok?(acceptedPlay?"START_PLAY":"START"):retry?"YIELD":"CANCEL");
            if(!ok)Console.Error.WriteLine(reason);
        } catch {return 4;}
        return ok?0:3;
    }
}
