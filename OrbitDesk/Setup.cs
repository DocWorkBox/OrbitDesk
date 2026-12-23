using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using System.Drawing;
using System.Linq;
using System.Threading.Tasks;

// Per-user installation. Updates are staged beside the installed copy, with
// a validated ownership marker. No Bluetooth, microphone or account access.
class OrbitInstaller:Form {
    static string Target {get{return Path.Combine(OrbitFolders.Local(),"Programs","OrbitDesk");}}
    const string Marker="OrbitDesk.package";
    const string Family="OrbitDesk-Windows-x64";
    readonly Button install=new Night.Capsule(true);
    readonly Label desc=new Label();
    readonly Activity progress=new Activity();
    bool working=false;
    static string Hash(Stream s){using(var alg=SHA256.Create())return BitConverter.ToString(alg.ComputeHash(s)).Replace("-","").ToLowerInvariant();}
    static void Safe(string path){
        if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new IOException("REPARSE");
    }
    // Remember only files we successfully created. A failed extraction must
    // neither leave a whole build on disk nor recursively erase a directory.
    sealed class Staging:IDisposable {
        public string Root{get;private set;}
        readonly List<string> files=new List<string>();
        readonly HashSet<string> dirs=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        public Staging(string folder){
            Root=Path.GetFullPath(folder);
            if(Directory.Exists(Root))throw new IOException("EXISTS");
            Directory.CreateDirectory(Root);Safe(Root);
        }
        public FileStream Create(string path){
            if(!path.StartsWith(Root+"\\",StringComparison.OrdinalIgnoreCase))throw new IOException("BAD_PATH");
            string dir=Root;
            Safe(dir);
            var relative=path.Substring(Root.Length+1);
            var parts=relative.Split('\\');
            for(int i=0;i<parts.Length-1;i++){
                dir=Path.Combine(dir,parts[i]);
                if(!Directory.Exists(dir)){
                    Directory.CreateDirectory(dir);
                    dirs.Add(dir.Substring(Root.Length+1));
                }
                Safe(dir);
            }
            var output=new FileStream(path,FileMode.CreateNew,FileAccess.Write);
            files.Add(relative);
            return output;
        }
        public void MoveTo(string destination){
            MoveDeployment(Root,destination);
            Root=destination;
        }
        public void Keep(){Root=null;}
        void Remove(string relative,bool directory){
            try{
                string path=Root;
                Safe(path);
                foreach(string part in relative.Split('\\')){
                    path=Path.Combine(path,part);
                    Safe(path);
                }
                if(directory)Directory.Delete(path,false);
                else File.Delete(path);
            }catch(IOException){}catch(UnauthorizedAccessException){}
        }
        public void Dispose(){
            if(Root==null)return;
            foreach(var f in files)Remove(f,false);
            foreach(var d in dirs.OrderByDescending(x=>x.Length))Remove(d,true);
            try{Safe(Root);Directory.Delete(Root,false);}
            catch(IOException){}catch(UnauthorizedAccessException){}
            Root=null;
        }
    }
    static void Extract(Staging files,Action<int,int> progress=null){
        string stage=files.Root;
        using(var raw=Assembly.GetExecutingAssembly().GetManifestResourceStream("Orbit.Payload"))
        using(var zip=new ZipArchive(raw,ZipArchiveMode.Read,false,Encoding.UTF8)){
            var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            long bytes=0;
            long full=zip.Entries.Sum(e=>e.Length);
            if(full<=0 || full>340000000)throw new IOException("BAD_PATH");
            int prior=0;
            foreach(var entry in zip.Entries){
                string dest=Path.GetFullPath(Path.Combine(stage,entry.FullName));
                bytes+=entry.Length;
                if(!dest.StartsWith(stage+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)
                    || entry.FullName.Contains(":") || !names.Add(dest) || bytes>340000000 || names.Count>1800)
                    throw new IOException("BAD_PATH");
                using(var input=entry.Open())
                using(var disk=files.Create(dest))input.CopyTo(disk);
                int step=(int)(bytes*72/full);
                if(progress!=null && step>prior){prior=step;progress(1,step);}
            }
            var manifest=Path.Combine(stage,Marker);
            var rows=File.ReadAllLines(manifest,Encoding.UTF8);
            if(rows[0]!=Family || rows.Length!=names.Count || !names.Remove(manifest))throw new IOException("MANIFEST");
            if(progress!=null)progress(2,73);
            int seen=0;
            foreach(string item in rows.Skip(1)){
                if(item.Length<67 || item.Substring(64,2)!="  ")throw new IOException("MANIFEST");
                var path=Path.GetFullPath(Path.Combine(stage,item.Substring(66)));
                if(!names.Remove(path))throw new IOException("LIST");
                using(var f=File.OpenRead(path))if(Hash(f)!=item.Substring(0,64))throw new IOException("BAD_HASH");
                int step=73+22*(++seen)/(rows.Length-1);
                if(progress!=null && step>prior){prior=step;progress(2,step);}
            }
            if(names.Count!=0)throw new IOException("LEFTOVER");
        }
        foreach(string p in new[]{"OrbitDesk.exe",@"engine\OrbitWorker.exe",@"ui\index.html"})
            if(!File.Exists(Path.Combine(stage,p)))throw new IOException("MISSING");
    }
    static void Shortcut(){
        string menu=Environment.GetFolderPath(Environment.SpecialFolder.Programs);
        if(!OrbitFolders.Valid(menu) || !Directory.Exists(menu))throw new IOException("MENU");
        string file=Path.Combine(menu,"星眸桌搭 · Orbit Desk.lnk");
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic lnk=shell.CreateShortcut(file);
        var target=Path.Combine(Target,"OrbitDesk.exe");
        if(File.Exists(file) && !String.Equals((string)lnk.TargetPath,target,StringComparison.OrdinalIgnoreCase))return;
        lnk.TargetPath=target;lnk.Arguments="";lnk.WorkingDirectory=Target;
        lnk.Description="星眸桌搭";lnk.IconLocation=target+",0";lnk.Save();
    }
    static void CheckDeployment(string home){
        Safe(home);
        string marker=Path.Combine(home,Marker);
        if(!File.Exists(marker) || new FileInfo(marker).Length>1048576)throw new IOException("NOT_OURS");
        Safe(marker);
        var rows=File.ReadAllLines(marker,Encoding.UTF8);
        if(rows.Length<4 || rows.Length>1800 || rows[0]!=Family)throw new IOException("NOT_OURS");
        var expected=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(var row in rows.Skip(1)){
            if(row.Length<67 || row.Substring(64,2)!="  ")throw new IOException("NOT_OURS");
            var rel=row.Substring(66);
            if(rel.Contains(":") || rel.Contains("\\") || rel.Split('/').Any(x=>String.IsNullOrEmpty(x) || x==".." || x=="." || x.TrimEnd(' ','.')!=x))
                throw new IOException("NOT_OURS");
            var path=Path.GetFullPath(Path.Combine(home,rel));
            if(!path.StartsWith(home+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)
                    || expected.ContainsKey(path))throw new IOException("NOT_OURS");
            expected.Add(path,row.Substring(0,64));
        }
        foreach(string p in new[]{"OrbitDesk.exe",@"engine\OrbitWorker.exe",@"ui\index.html"})
            if(!expected.ContainsKey(Path.Combine(home,p)))throw new IOException("NOT_OURS");
        var dirs=new Stack<string>();
        dirs.Push(home);
        long total=0;
        int visited=0;
        while(dirs.Count!=0){
            var here=dirs.Pop();
            if(++visited>1800)throw new IOException("NOT_OURS");
            foreach(var child in Directory.EnumerateFileSystemEntries(here)){
                Safe(child);
                if(Directory.Exists(child)){dirs.Push(child);continue;}
                if(child==marker)continue;
                string digest;
                if(!expected.TryGetValue(child,out digest))throw new IOException("NOT_OURS");
                using(var file=File.OpenRead(child)){
                    total+=file.Length;
                    if(total>340000000 || Hash(file)!=digest)throw new IOException("NOT_OURS");
                }
                expected.Remove(child);
            }
        }
        if(expected.Count!=0)throw new IOException("NOT_OURS");
    }
    static void CheckIdle(string target){
        foreach(string n in new[]{"OrbitDesk","OrbitWorker","DotVoice","DotSetup","MimiVoice","MimiSetup","WebMeter","DockWakeInput","DockKeys","DockReconnect","DotCallActivity"})
            foreach(var p in Process.GetProcessesByName(n))using(p){
                string path=null;
                try{path=p.MainModule.FileName;}catch{}
                if(path!=null && path.StartsWith(target+"\\",StringComparison.OrdinalIgnoreCase))
                    throw new IOException("RUNNING");
            }
    }
    // Security scanning may hold a freshly extracted file momentarily.
    // Retry just the rename. Recheck that the same two paths are still
    // eligible after each wait. Never remove or replace a new destination.
    static void MoveDeployment(string source,string destination){
        string parent=Path.GetDirectoryName(source);
        if(!String.Equals(parent,Path.GetDirectoryName(destination),StringComparison.OrdinalIgnoreCase))
            throw new IOException("NOT_OURS");
        for(int attempt=0;;attempt++){
            try{Directory.Move(source,destination);return;}
            catch(Exception e){
                int win=e.HResult & 0xffff;
                if(attempt>=4 || (!(e is UnauthorizedAccessException) && !(e is IOException))
                    || (win!=5 && win!=32 && win!=33))throw;
                System.Threading.Thread.Sleep(75<<attempt);
                Safe(parent);
                if(!Directory.Exists(source) || File.Exists(destination) || Directory.Exists(destination))throw;
                CheckIdle(source);
                CheckDeployment(source);
            }
        }
    }
    static void Deploy(string location=null,Action<int,int> meter=null){
        using(var files=Install(location??Target,meter,null)){
            files.Keep();
        }
    }
    // A verification run owns both temporary copies. On a normal update
    // the previous, validated install is always preserved for the owner.
    static Staging Install(string target,Action<int,int> meter,Staging fixture){
        string parent=Path.GetDirectoryName(target);
        Directory.CreateDirectory(parent);Safe(parent);
        bool updating=Directory.Exists(target);
        if(updating){CheckIdle(target);CheckDeployment(target);}
        var stage=Path.Combine(parent,".orbit-next-"+Guid.NewGuid().ToString("N").Substring(0,20));
        var backup=Path.Combine(parent,"OrbitDesk.previous-"+DateTime.Now.ToString("yyyyMMdd-HHmmss-fff"));
        var files=new Staging(stage);
        try{
            Extract(files,meter);
            if(meter!=null)meter(3,97);
            CheckDeployment(stage);
            if(updating){
                CheckIdle(target);CheckDeployment(target);
                if(fixture!=null)fixture.MoveTo(backup);
                else MoveDeployment(target,backup);
            }
            try{files.MoveTo(target);}
            catch{
                if(updating && !Directory.Exists(target)){
                    if(fixture!=null)fixture.MoveTo(target);
                    else MoveDeployment(backup,target);
                }
                throw;
            }
            return files;
        }catch{files.Dispose();throw;}
    }
    sealed class DeskArt:Control {
        readonly Bitmap body;
        Bitmap eyes;
        static Bitmap Get(string key){
            using(var stream=typeof(OrbitInstaller).Assembly.GetManifestResourceStream(key)){
                if(stream==null)return null;
                using(var image=Image.FromStream(stream))return new Bitmap(image);
            }
        }
        public DeskArt(){
            DoubleBuffered=true;TabStop=false;AccessibleRole=AccessibleRole.Graphic;AccessibleName="闪电黄桌搭";
            body=Get("Orbit.Shell");
        }
        public void Face(string id){
            if(eyes!=null)eyes.Dispose();
            eyes=Get("Orbit.Face."+id);
            if(eyes!=null)eyes.RotateFlip(RotateFlipType.Rotate270FlipNone);
            Invalidate();
        }
        protected override void OnPaint(PaintEventArgs e){
            if(body==null)return;
            var g=e.Graphics;
            g.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode=System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
            int size=Math.Min(Width,Height);
            g.DrawImage(body,new Rectangle(0,0,size,size));
            if(eyes!=null){
                int w=(int)Math.Round(size*.364),h=(int)Math.Round(w*192f/490);
                var dest=new Rectangle((size-w)/2,(int)Math.Round(size*.3625-h*.5),w,h);
                using(var area=new System.Drawing.Drawing2D.GraphicsPath()){
                    area.AddArc(dest.Left,dest.Top,h,h,90,180);
                    area.AddArc(dest.Right-h,dest.Top,h,h,-90,180);area.CloseFigure();
                    g.SetClip(area);g.DrawImage(eyes,dest);g.ResetClip();
                }
            }
        }
        protected override void Dispose(bool disposing){
            if(disposing){if(body!=null)body.Dispose();if(eyes!=null)eyes.Dispose();}
            base.Dispose(disposing);
        }
    }
    sealed class Activity:Control {
        int stage,percent;
        public Activity(){DoubleBuffered=true;TabStop=false;AccessibleRole=AccessibleRole.ProgressBar;}
        public void Set(int mode,int value){stage=mode;percent=value;AccessibleName=value+"%";Invalidate();}
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;
            g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            float height=Height*.45f,top=(Height-height)/2;
            Night.Fill(g,new RectangleF(0,top,Width,height),height,Night.Line);
            if(percent>0)Night.Fill(g,new RectangleF(0,top,Math.Max(height,Width*percent/100f),height),height,
                stage==4?Night.Accent:Night.Blue);
        }
    }
    sealed class Glyph:Control {
        public int Mode;
        public Glyph(){DoubleBuffered=true;TabStop=false;AccessibleRole=AccessibleRole.Graphic;}
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;
            g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.ScaleTransform(Width/44f,Height/44f);
            bool error=Mode<0;
            var ink=error?Night.Warn:Night.Accent;
            var bg=Night.Contrast?Night.Card:error?Color.FromArgb(57,40,21):Color.FromArgb(18,43,70);
            Night.Fill(g,new RectangleF(0,0,44,44),14,bg);
            using(var p=new Pen(ink,2f)){
                p.StartCap=p.EndCap=System.Drawing.Drawing2D.LineCap.Round;
                p.LineJoin=System.Drawing.Drawing2D.LineJoin.Round;
                if(error){
                    g.DrawEllipse(p,12,12,20,20);g.DrawLine(p,22,16.5f,22,23);g.DrawLine(p,22,27,22,27.2f);
                }else if(Mode==4){
                    g.DrawEllipse(p,12,12,20,20);
                    g.DrawLines(p,new[]{new Point(17,22),new Point(21,26),new Point(28,19)});
                }else if(Mode==0){
                    g.DrawPolygon(p,new[]{new Point(11,16),new Point(13,14),new Point(20,14),new Point(23,17),
                        new Point(31,17),new Point(33,19),new Point(33,29),new Point(31,31),new Point(13,31),new Point(11,29)});
                    g.DrawLine(p,12,20,32,20);
                }else{
                    g.DrawArc(p,12,12,20,20,-70,295);g.DrawLine(p,22,16,22,22);g.DrawLine(p,22,22,26,24);
                }
            }
        }
    }
    readonly bool update=Directory.Exists(Target);
    readonly Label title=new Label(),note=new Label(),caption=new Label(),percent=new Label();
    readonly Button cancel=new Night.Capsule();
    readonly Night.Surface card=new Night.Surface();
    readonly DeskArt art=new DeskArt();
    readonly Glyph glyph=new Glyph();
    readonly ToolTip tip=new ToolTip();
    bool ready;
    void Stage(int phase,int value,string problem){
        bool active=phase>=1 && phase<=3, issue=phase<0;
        ready=phase==4;
        string verb=update?"更新":"安装";
        title.Text=issue?"暂时无法"+verb:ready?verb+"完成":active?"正在"+verb+"星眸桌搭":verb+"星眸桌搭";
        art.Face(issue?"interrupted":ready?"done":phase==2?"thinking":active?"working":"idle");
        glyph.Mode=phase;glyph.Invalidate();
        caption.Text=issue?(problem!=null && problem.Contains("停止语音待机")?"星眸桌搭仍在运行":"请检查安装条件"):ready?(update?"已保留设置和设备授权":"星眸桌搭已就绪"):
            phase==1?"正在解压应用文件":phase==2?"正在校验文件完整性":phase==3?(update?"正在备份旧版并更新":"正在保存应用"):
            update?"更新位置":"安装位置";
        caption.ForeColor=issue?Night.Warn:Night.Ink;
        desc.Text=issue?problem:ready?(problem??(update?"旧版本已备份，与新版保存在同一父目录。":"可以从 Windows 开始菜单打开星眸桌搭。")):Target;
        desc.Visible=!active;
        tip.SetToolTip(desc,desc.Text);
        percent.Visible=progress.Visible=active;
        DisplayProgress(phase,value);
        note.Text=ready?"":issue?"安装程序不会强制关闭其他应用。":update?"保留个人设置和设备授权，自动备份旧版。":"仅当前账户可用，安装时不开启麦克风。";
        cancel.Text=ready?"关闭":"取消";cancel.Visible=!active;
        install.Text=ready?"打开星眸桌搭":issue?"重试":active?verb+"中…":"开始"+verb;
        install.Enabled=!active;
    }
    void DisplayProgress(int phase,int value){
        percent.Text=value.ToString()+"%";
        progress.Set(phase,value);
    }
    OrbitInstaller(){
        Text="星眸桌搭";Font=Night.Type(10f);AutoScaleMode=AutoScaleMode.None;
        StartPosition=FormStartPosition.CenterScreen;ClientSize=new Size(600,346);
        MaximizeBox=false;FormBorderStyle=FormBorderStyle.FixedDialog;
        Night.Apply(this);
        var kind=new Label{Text="ORBIT DESK",Font=Night.Type(9f,true),ForeColor=Night.Accent};
        var build=new Label{Text="1.0.1   ·   Windows 64 位",ForeColor=Night.Muted};
        kind.SetBounds(29,28,260,24);
        title.SetBounds(26,53,402,53);title.Font=Night.Type(22,true);title.ForeColor=Night.Ink;
        build.SetBounds(29,108,348,26);art.SetBounds(425,1,153,153);
        card.SetBounds(28,154,544,100);glyph.SetBounds(21,28,44,44);
        caption.SetBounds(82,21,421,27);caption.Font=Night.Type(11,true);
        desc.SetBounds(82,51,441,39);desc.ForeColor=Night.Muted;desc.UseMnemonic=false;
        desc.Font=Night.Type(9.5f);desc.AutoEllipsis=true;
        percent.SetBounds(447,18,75,27);percent.ForeColor=Night.Accent;percent.TextAlign=ContentAlignment.MiddleRight;
        progress.SetBounds(83,54,437,16);
        card.Controls.AddRange(new Control[]{caption,desc,percent,progress,glyph});
        note.SetBounds(30,273,263,52);note.ForeColor=Night.Muted;note.Font=Night.Type(9.25f);note.TextAlign=ContentAlignment.MiddleLeft;
        cancel.SetBounds(319,275,96,45);cancel.DialogResult=DialogResult.Cancel;
        install.SetBounds(425,275,147,45);install.Font=Night.Type(10.25f,true);
        Controls.AddRange(new Control[]{kind,title,build,art,card,note,cancel,install});
        CancelButton=cancel;ActiveControl=cancel;
        Stage(0,0,null);
        Night.FinishLayout(this);
        FormClosing+=(o,e)=>{e.Cancel=working;};
        Disposed+=(o,e)=>tip.Dispose();
        cancel.Click+=(o,e)=>{if(!working)Close();};
        install.Click+=async(o,e)=>{
            if(working)return;
            if(ready){
                try{
                    CheckDeployment(Target);
                    using(var child=Process.Start(new ProcessStartInfo(Path.Combine(Target,"OrbitDesk.exe")){
                        UseShellExecute=false,WorkingDirectory=Target})){
                        if(child==null)throw new IOException();
                    }
                    Close();
                }catch{desc.Text="请从 Windows 开始菜单或安装目录打开应用。";}
                return;
            }
            working=true;
            Stage(1,0,null);
            int last=1;
            try {
                Action<int,int> meter=(phase,value)=>{
                    BeginInvoke((Action)(()=>{
                        if(!working || IsDisposed)return;
                        if(last!=phase){Stage(phase,value,null);last=phase;}
                        else DisplayProgress(phase,value);
                    }));
                };
                await Task.Run(()=>Deploy(null,meter));
                string message=null;
                try{Shortcut();}catch{message="未能添加开始菜单快捷方式。可从安装目录打开应用。";}
                Stage(4,100,message);
            }catch(Exception ex){
                string reason=ex is PathTooLongException?"安装路径过长，请把免安装版解压到较短的本机路径。":
                    ex.Message=="RUNNING"?"请先结束手环联动、停止语音待机并关闭星眸桌搭，然后重试。":
                    ex.Message=="NOT_OURS"?"安装目录内有其他文件，已停止更新。请检查目录或使用免安装版。":
                    "请检查安装包、可用磁盘空间和安装目录的写入权限。";
                Stage(-1,0,reason);
            }finally{working=false;}
        };
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")]static extern bool SetProcessDPIAware();
    [STAThread]static int Main(string[] args){
        if(!OrbitFolders.Ready()){
            if(args.Length==0)MessageBox.Show("找不到 Windows 本地应用数据目录。请检查当前登录账号的 LOCALAPPDATA 设置，再运行安装器。","星眸桌搭");
            return 17;
        }
        if(args.Length==1 && args[0]=="--update-current-user"){
            if(!Directory.Exists(Target))return 7;
            try{Deploy();CheckDeployment(Target);try{Shortcut();}catch{return 8;}return 0;}
            catch(Exception e){return e.Message=="RUNNING"?9:e.Message=="NOT_OURS"?10:6;}
        }
        if(args.Length==1 && args[0]=="--verify-update"){
            try{
                string folder=Path.Combine(Path.GetTempPath(),"ut-"+Guid.NewGuid().ToString("N").Substring(0,16));
                string fixture=Path.Combine(folder,"OrbitDesk");
                using(var scratch=new Staging(folder))
                using(var previous=Install(fixture,null,null))
                using(var current=Install(fixture,null,previous)){
                    CheckDeployment(fixture);
                    CheckDeployment(previous.Root);
                    using(var writer=new StreamWriter(current.Create(Path.Combine(fixture,"unknown.data"))))writer.Write("untracked");
                    try{CheckDeployment(fixture);return 11;}catch(IOException problem){if(problem.Message!="NOT_OURS")return 12;}
                    File.AppendAllText(Path.Combine(previous.Root,"ui","index.html"),"changed");
                    try{CheckDeployment(previous.Root);return 13;}catch(IOException problem){if(problem.Message!="NOT_OURS")return 14;}
                    return 0;
                }
            }catch(PathTooLongException){return 16;}catch{return 3;}
        }
        if(args.Length==1 && args[0]=="--install-current-user"){
            if(Directory.Exists(Target))return 7;
            try {Deploy();}catch{return 6;}
            try {Shortcut();}catch{return 8;}
            return 0;
        }
        if(args.Length==1 && args[0]=="--verify-only"){
            try{
                var stage=Path.Combine(Path.GetTempPath(),"odv-"+Guid.NewGuid().ToString("N").Substring(0,24));
                using(var instance=new Staging(stage)){
                    Extract(instance);
                    using(var p=Process.Start(new ProcessStartInfo(Path.Combine(stage,"OrbitDesk.exe"),"--self-test")
                        {UseShellExecute=false,CreateNoWindow=true,WindowStyle=ProcessWindowStyle.Hidden})){
                        if(!p.WaitForExit(40000)){instance.Keep();return 5;}
                        return p.ExitCode;
                    }
                }
            }catch(PathTooLongException){return 16;}catch{return 3;}
        }
        if(args.Length!=0)return 2;
        SetProcessDPIAware();Application.EnableVisualStyles();Application.Run(new OrbitInstaller());return 0;
    }
}
