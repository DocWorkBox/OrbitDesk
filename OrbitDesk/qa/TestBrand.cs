// Read icons from the compiled files without starting them. The contact
// sheet is an offscreen WinForms control at 1:1 source pixel dimensions.
using System;
using System.IO;
using System.Drawing;
using System.Drawing.Imaging;
using System.Security.Cryptography;
using System.Runtime.InteropServices;
using System.Linq;
using System.Windows.Forms;

static class TestBrand {
    [DllImport("user32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern uint PrivateExtractIcons(string file,int index,int width,int height,IntPtr[] handles,uint[] ids,uint count,uint flags);
    [DllImport("user32.dll")]static extern bool DestroyIcon(IntPtr h);
    [DllImport("user32.dll")]static extern bool SetProcessDPIAware();
    static readonly int[] Sizes={16,20,24,28,32,36,40,48,56,60,64,72,96,128,256};
    static Bitmap Load(string name,int size){
        var ptr=new IntPtr[1];
        if(PrivateExtractIcons(name,0,size,size,ptr,new uint[1],1,0)!=1 || ptr[0]==IntPtr.Zero)
            throw new InvalidDataException("Missing Windows icon: "+Path.GetFileName(name));
        try{
            using(var icon=Icon.FromHandle(ptr[0])){
                if(icon.Width!=size || icon.Height!=size)throw new InvalidDataException("Wrong resolution");
                return icon.ToBitmap();
            }
        }finally{DestroyIcon(ptr[0]);}
    }
    static byte[] Digest(Bitmap input){
        using(var sink=new MemoryStream())using(var sha=SHA256.Create()){
            input.Save(sink,ImageFormat.Png);return sha.ComputeHash(sink.ToArray());
        }
    }
    static void LabelFor(Control root,int x,int y,int w,int h,string text,int size,Color color,bool bold=false){
        var item=new Label{Text=text,TextAlign=ContentAlignment.MiddleLeft,ForeColor=color,Font=new Font(
            "Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel),UseMnemonic=false};
        item.SetBounds(x,y,w,h);root.Controls.Add(item);
    }
    static void Add(Control root,int x,int y,Bitmap image){
        var view=new PictureBox{SizeMode=PictureBoxSizeMode.Normal,Image=image};
        view.SetBounds(x,y,image.Width,image.Height);
        view.Disposed+=(s,e)=>image.Dispose();
        root.Controls.Add(view);
    }
    static void Gallery(string dest,string desk,string dot,string voice,string install,string worker){
        using(var root=new Panel{BackColor=Night.Background,Size=new Size(1232,680)})
        using(var image=new Bitmap(root.Width,root.Height)){
            LabelFor(root,55,28,1100,52,"星眸桌搭   /   Windows 图标",31,Night.Ink,true);
            LabelFor(root,57,89,1100,29,"从安装包和程序文件提取   ·   原始像素大小",18,Night.Muted);
            var main=new Night.Surface();main.SetBounds(54,155,365,464);root.Controls.Add(main);
            Add(main,54,49,Load(desk,256));
            LabelFor(main,35,351,290,39,"应用图标",23,Night.Ink,true);
            LabelFor(main,35,394,290,32,"256 px   ·   透明背景",18,Night.Muted);
            var shell=new Night.Surface();shell.SetBounds(440,155,738,211);root.Controls.Add(shell);
            LabelFor(shell,30,25,625,35,"开始菜单与安装包",22,Night.Ink,true);
            int j=0;
            foreach(string exe in new[]{desk,dot,voice,install,worker}){
                int x=34+j*138;
                Add(shell,x,81,Load(exe,48));
                LabelFor(shell,x-3,149,124,32,new[]{"主程序","Dot 绑定","语音待机","安装向导","后台引擎"}[j],17,Night.Muted);
                j++;
            }
            var panel=new Night.Surface();panel.SetBounds(440,386,738,233);root.Controls.Add(panel);
            LabelFor(panel,30,23,580,40,"通知区域与任务栏",22,Night.Ink,true);
            foreach(int n in new[]{0,1}){
                bool light=n==1;
                var bar=new Panel{BackColor=light?Color.FromArgb(236,237,242):Color.FromArgb(39,40,45)};
                bar.SetBounds(30,78+n*62,677,60);panel.Controls.Add(bar);
                int x=33;
                foreach(int k in new[]{16,20,24,28,32,36,40,48}){
                    Add(bar,x-k/2,30-k/2,Load(k<25?voice:desk,k));x+=86;
                }
            }
            root.CreateControl();root.DrawToBitmap(image,root.ClientRectangle);
            image.Save(dest,ImageFormat.Png);
        }
    }
    [STAThread]static int Main(string[] args){
        try{
            SetProcessDPIAware();Application.EnableVisualStyles();
            if(args.Length!=4)return 2;
            string desktop=Path.Combine(args[1],"OrbitDesk.exe");
            string worker=Path.Combine(args[1],@"engine\OrbitWorker.exe");
            string voice=Path.Combine(args[1],@"engine\_internal\webdot\DotVoice.exe");
            string setup=Path.Combine(Path.GetDirectoryName(voice),"DotSetup.exe");
            foreach(int size in Sizes)using(var sample=Load(args[0],size)){
                var expected=Digest(sample);
                if(sample.GetPixel(0,0).A!=0)throw new InvalidDataException("Missing alpha");
                foreach(string file in new[]{desktop,setup,voice,worker,args[2]}){
                    using(var actual=Load(file,size))
                        if(!expected.SequenceEqual(Digest(actual)))
                            throw new InvalidDataException("Shell icon differs: "+Path.GetFileName(file)+" "+size);
                }
                if(size<=64){
                    using(var icon=Night.Brand(size))
                    using(var actual=icon.ToBitmap()){
                        if(actual.Size!=sample.Size || !expected.SequenceEqual(Digest(actual)))
                            throw new InvalidDataException("Runtime frame differs: "+size);
                    }
                }
            }
            Gallery(args[3],desktop,setup,voice,args[2],worker);
            Console.WriteLine("BRAND_OK 5 executables x "+Sizes.Length+" sizes + runtime icon frames 16..64");
            return 0;
        }catch(Exception e){Console.Error.WriteLine(e.ToString());return 1;}
    }
}
