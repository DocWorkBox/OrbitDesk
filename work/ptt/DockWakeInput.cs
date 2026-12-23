// Local keyword detector transport.  Only --wake-frames may open an endpoint.
// stdin: keep open; any byte (including STOP) or EOF revokes the lease.
// stdout: raw 16 kHz 16-bit mono little-endian PCM; stderr: READY\n once.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

internal sealed class DockWakeInput {
    // Only Rotated permits the parent to consider starting a fresh lease.
    internal const int Continue=-1, Stopped=0, InvalidPipe=2, WrongInput=3, Locked=4, Failed=5, Rotated=6;
    const int LimitMs=30*60*1000;
    const int WriteLimitMs=200;
    const int FileNameInfo=2, SessionInfoEx=25;
    const uint PipeNowait=1;
    [DllImport("kernel32")] static extern IntPtr GetStdHandle(int which);
    [DllImport("kernel32")] static extern uint GetFileType(IntPtr h);
    [DllImport("kernel32")] static extern bool GetFileInformationByHandleEx(IntPtr h,int info,[Out] byte[] data,int length);
    [DllImport("kernel32")] static extern bool GetNamedPipeInfo(IntPtr h,out uint flags,IntPtr a,IntPtr b,IntPtr c);
    [DllImport("kernel32")] static extern bool GetNamedPipeServerProcessId(IntPtr h,out uint pid);
    [DllImport("kernel32")] static extern bool SetNamedPipeHandleState(IntPtr h,ref uint mode,IntPtr a,IntPtr b);
    [DllImport("kernel32")] static extern bool PeekNamedPipe(IntPtr h,IntPtr buffer,uint n,IntPtr read,out uint pending,IntPtr remaining);
    [DllImport("kernel32")] static extern bool WriteFile(IntPtr h,IntPtr data,int size,out int n,IntPtr ov);
    [DllImport("kernelbase")] static extern bool CompareObjectHandles(IntPtr a,IntPtr b);
    [DllImport("wtsapi32")] static extern bool WTSQuerySessionInformationW(IntPtr server,int session,int kind,out IntPtr info,out uint length);
    [DllImport("wtsapi32")] static extern void WTSFreeMemory(IntPtr info);

    readonly IntPtr input,output,notice;
    readonly Stopwatch clock=Stopwatch.StartNew();
    readonly Func<bool> unlocked;
    long nextLockCheck;
    int revoked=Continue;

    DockWakeInput(IntPtr input,IntPtr output,IntPtr notice,Func<bool> unlocked) {
        this.input=input; this.output=output; this.notice=notice;
        this.unlocked=unlocked;
    }

    // CreatePipe handles on this Windows build have no file name. Reject files,
    // consoles, named pipes, message pipes and mixed-owner stdio redirection.
    static bool Anonymous(IntPtr h,bool read,out uint owner) {
        owner=0;
        uint flags;
        byte[] name=new byte[256];
        return GetFileType(h)==3 &&
               GetNamedPipeInfo(h,out flags,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero) &&
               flags==(read?1U:0U) &&
               GetFileInformationByHandleEx(h,FileNameInfo,name,name.Length) && BitConverter.ToUInt32(name,0)==0 &&
               GetNamedPipeServerProcessId(h,out owner) && owner!=0;
    }

    bool PreparePipes() {
        uint a,b,c,mode=PipeNowait;
        return Anonymous(input,true,out a) && Anonymous(output,false,out b) && Anonymous(notice,false,out c) &&
               a==b && b==c && !CompareObjectHandles(output,notice) &&
               SetNamedPipeHandleState(output,ref mode,IntPtr.Zero,IntPtr.Zero) &&
               SetNamedPipeHandleState(notice,ref mode,IntPtr.Zero,IntPtr.Zero);
    }

    static bool ActiveSession(int expected,int level,int actual,int state,int flags) {
        return expected>0 && level==1 && actual==expected && state==0 && flags==1;
    }

    static bool Unlocked(int session) {
        IntPtr info; uint length;
        if(!WTSQuerySessionInformationW(IntPtr.Zero,session,SessionInfoEx,out info,out length))return false;
        try {
            // WTSINFOEXW on x64: Level, 4-byte padding, then Level1's
            // SessionId, SessionState and SessionFlags. Unknown fails closed.
            return info!=IntPtr.Zero && length>=20 &&
                ActiveSession(session,Marshal.ReadInt32(info),Marshal.ReadInt32(info,8),
                                      Marshal.ReadInt32(info,12),Marshal.ReadInt32(info,16));
        } finally { WTSFreeMemory(info); }
    }

    internal int Check(bool force=false,bool samplesDone=false) {
        return CheckAt(clock.ElapsedMilliseconds,force,samplesDone);
    }
    int CheckAt(long now,bool force=false,bool samplesDone=false) {
        if(revoked!=Continue)return revoked;
        uint pending;
        if(!PeekNamedPipe(input,IntPtr.Zero,0,IntPtr.Zero,out pending,IntPtr.Zero) || pending!=0)
            return revoked=Stopped;
        if(now<0)return revoked=Failed;
        bool due=samplesDone || now>=LimitMs;
        // Never report a normal lease boundary when lock and expiry coincide.
        if(force || due || now>=nextLockCheck) {
            if(!unlocked())return revoked=Locked;
            nextLockCheck=now+100;
        }
        if(due)return revoked=Rotated;
        return Continue;
    }

    internal int Ready() {
        byte[] marker=Encoding.ASCII.GetBytes("READY\n");
        return Write(notice,marker,marker.Length);
    }

    internal int Push(byte[] pcm,int count) {
        if(count<0 || count>pcm.Length || (count&1)!=0)return Failed;
        try { return Write(output,pcm,count); }
        finally { Array.Clear(pcm,0,count); }
    }

    // A stalled reader must never leave an open microphone behind. PIPE_NOWAIT
    // makes synchronous WriteFile return even with a full anonymous pipe.
    int Write(IntPtr h,byte[] bytes,int count) {
        long start=clock.ElapsedMilliseconds;
        GCHandle pin=GCHandle.Alloc(bytes,GCHandleType.Pinned);
        try {
            for(int offset=0;offset<count;) {
                int status=Check();
                if(status!=Continue)return status;
                if(clock.ElapsedMilliseconds-start>=WriteLimitMs)return Failed;
                int sent,chunk=Math.Min(640,count-offset);
                if(!WriteFile(h,IntPtr.Add(pin.AddrOfPinnedObject(),offset),chunk,out sent,IntPtr.Zero) ||
                     sent<0 || sent>chunk)return Failed;
                if(sent==0)Thread.Sleep(3);
                offset+=sent;
            }
            return Continue;
        } finally { pin.Free(); }
    }

    // Tests exercise only synthetic bytes, memory and private anonymous pipes.
    static bool SelfTest() {
        if(!ActiveSession(7,1,7,0,1) || ActiveSession(7,1,7,0,0) || ActiveSession(7,1,7,0,-1) ||
           ActiveSession(7,1,8,0,1) || ActiveSession(7,1,7,4,1) || !DockInput.WakeFormatTest())return false;
        using(var ctl=new AnonymousPipeServerStream(PipeDirection.In))
        using(var audio=new AnonymousPipeServerStream(PipeDirection.Out))
        using(var state=new AnonymousPipeServerStream(PipeDirection.Out)) {
            IntPtr i=ctl.SafePipeHandle.DangerousGetHandle();
            IntPtr o=audio.SafePipeHandle.DangerousGetHandle();
            IntPtr e=state.SafePipeHandle.DangerousGetHandle();
            bool active=true;
            var test=new DockWakeInput(i,o,e,delegate{return active;});
            if(!test.PreparePipes() || new DockWakeInput(i,o,o,delegate{return true;}).PreparePipes())return false;
            var boundary=new DockWakeInput(i,o,e,delegate{return active;});
            if(boundary.CheckAt(LimitMs-1)!=Continue || boundary.CheckAt(LimitMs)!=Rotated ||
               boundary.Check()!=Rotated || new DockWakeInput(i,o,e,delegate{return true;}).CheckAt(-1)!=Failed ||
               new DockWakeInput(i,o,e,delegate{return true;}).Check(false,true)!=Rotated)return false;
            if(test.Ready()!=Continue)return false;
            byte[] packet={1,2,3,4};
            if(test.Push(packet,4)!=Continue || BitConverter.ToInt32(packet,0)!=0)return false;
            using(var read=new AnonymousPipeClientStream(PipeDirection.In,audio.ClientSafePipeHandle))
            using(var ready=new AnonymousPipeClientStream(PipeDirection.In,state.ClientSafePipeHandle)) {
                for(int n=1;n<=4;n++)if(read.ReadByte()!=n)return false;
                foreach(byte b in Encoding.ASCII.GetBytes("READY\n"))if(ready.ReadByte()!=b)return false;
                active=false;
                if(test.CheckAt(LimitMs)!=Locked ||
                   new DockWakeInput(i,o,e,delegate{return false;}).Check(false,true)!=Locked)return false;
                active=true;
                if(test.Push(packet,4)!=Locked)return false;
                var blocked=new DockWakeInput(i,o,e,delegate{return true;});
                if(blocked.Push(new byte[131072],131072)!=Failed)return false;
            }
            var stopped=new DockWakeInput(i,o,e,delegate{return true;});
            using(var sender=new AnonymousPipeClientStream(PipeDirection.Out,ctl.ClientSafePipeHandle)) {
                byte[] stop=Encoding.ASCII.GetBytes("STOP\n");
                sender.Write(stop,0,stop.Length);
                if(stopped.CheckAt(LimitMs)!=Stopped)return false;
            }
        }
        using(var ctl=new AnonymousPipeServerStream(PipeDirection.In)) {
            var eof=new DockWakeInput(ctl.SafePipeHandle.DangerousGetHandle(),IntPtr.Zero,IntPtr.Zero,delegate{return true;});
            if(eof.Check()!=Continue)return false;
            ctl.DisposeLocalCopyOfClientHandle();
            return eof.Check()==Stopped;
        }
    }

    [STAThread] static int Main(string[] args) {
        try {
            if(args.Length!=1)return InvalidPipe;
            if(args[0]=="--check-access")return DockAccess.Show();
            if(args[0]=="--self-test") {
                bool ok=SelfTest() && DockAccess.SelfTest();
                Console.WriteLine(ok?"PASS":"FAIL");
                return ok?0:1;
            }
            bool test=args[0]=="--test-pipes";
            if(!test && args[0]!="--wake-frames")return InvalidPipe;
            if(!test && !DockTarget.Valid)return WrongInput;
            int session;
            using(var process=Process.GetCurrentProcess())session=process.SessionId;
            var link=new DockWakeInput(GetStdHandle(-10),GetStdHandle(-11),GetStdHandle(-12),
                                       delegate{return Unlocked(session);});
            if(!link.PreparePipes())return InvalidPipe;
            if(test)return 0; // No audio device or session query on this path.
            int status=link.Check(true);
            return status==Continue?DockInput.WakeFrames(link):status;
        } catch { return Failed; }
    }
}

internal static partial class DockInput {
    internal static bool WakeFormatTest() {
        return Rate==16000 && BitConverter.IsLittleEndian && DockTarget.TestLabels();
    }

    internal static int WakeFrames(DockWakeInput link) {
        var inputs=FindInputs();
        try {
            if(inputs.Count!=1)return DockWakeInput.WrongInput;
            var mic=inputs[0];
            string id=IdOf(mic);
            if(!BoundInput(mic,id))return DockWakeInput.WrongInput;
            int status=link.Check(true);
            if(status!=DockWakeInput.Continue)return status;
            int result=StreamWakeFrames(mic,id,link);
            if(result==DockWakeInput.Rotated && !IsCurrentInput(mic,id))return DockWakeInput.WrongInput;
            return result;
        } finally { foreach(var entry in inputs)Marshal.ReleaseComObject(entry); }
    }

    static int StreamWakeFrames(IMMDevice mic,string id,DockWakeInput link) {
        byte[] packet=new byte[Rate*2/5]; // At most the requested 200 ms WASAPI buffer.
        Guid iid=AudioClientId;
        object obj;
        mic.Activate(ref iid,23,IntPtr.Zero,out obj);
        var stream=(IAudioClient)obj;
        IInputFrames cap=null;
        bool running=false;
        try {
            var format=new Wave{type=1,channels=1,rate=Rate,byteRate=Rate*2,align=2,bits=16,extra=0};
            stream.Initialize(0,0x88080000U,2000000,0,ref format,IntPtr.Zero);
            iid=typeof(IInputFrames).GUID;
            stream.GetService(ref iid,out obj);
            cap=(IInputFrames)obj;
            if(!IsCurrentInput(mic,id))return DockWakeInput.WrongInput;
            int status=link.Check(true);
            if(status!=DockWakeInput.Continue)return status;
            var watch=Stopwatch.StartNew();
            stream.Start(); running=true;
            status=link.Ready();
            if(status!=DockWakeInput.Continue)return status;
            long checkAt=500;
            int remaining=Rate*30*60;
            while(remaining>0) {
                status=link.Check();
                if(status!=DockWakeInput.Continue)return status;
                if(watch.ElapsedMilliseconds>=checkAt) {
                    if(!IsCurrentInput(mic,id))return DockWakeInput.WrongInput;
                    checkAt=watch.ElapsedMilliseconds+500;
                    status=link.Check(true);
                    if(status!=DockWakeInput.Continue)return status;
                }
                uint available;
                cap.GetNextPacketSize(out available);
                if(available==0){Thread.Sleep(4);continue;}
                IntPtr data; uint frames,flags; int count;
                cap.GetBuffer(out data,out frames,out flags,IntPtr.Zero,IntPtr.Zero);
                try {
                    count=checked((int)frames*2);
                    if(count>packet.Length)return DockWakeInput.Failed;
                    if(frames>remaining)return link.Check(true,true);
                    if((flags&2)==0 && count!=0) {
                        if(data==IntPtr.Zero)return DockWakeInput.Failed;
                        Marshal.Copy(data,packet,0,count);
                    }
                    // For AUDCLNT_BUFFERFLAGS_SILENT the cleared packet is already zero.
                } finally { cap.ReleaseBuffer(frames); }
                status=link.Push(packet,count);
                if(status!=DockWakeInput.Continue)return status;
                remaining-=count/2;
            }
            return link.Check(true,true);
        } finally {
            Array.Clear(packet,0,packet.Length);
            try { if(running)stream.Stop(); }
            finally {
                if(cap!=null)Marshal.ReleaseComObject(cap);
                Marshal.ReleaseComObject(stream);
            }
        }
    }
}
