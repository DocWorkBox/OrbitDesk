using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyProduct("星眸桌搭 · Orbit Desk")]
[assembly: System.Reflection.AssemblyVersion("1.0.1.0")]
[assembly: System.Reflection.AssemblyFileVersion("1.0.1")]
[assembly: System.Reflection.AssemblyInformationalVersion("1.0.1")]
#if ORBIT_INSTALLER
[assembly: System.Reflection.AssemblyTitle("星眸桌搭安装程序")]
#elif ORBIT_Setup
[assembly: System.Reflection.AssemblyTitle("星眸桌搭 · 绑定 Dot")]
#elif ORBIT_Voice
[assembly: System.Reflection.AssemblyTitle("星眸桌搭 · Dot 通话")]
#else
[assembly: System.Reflection.AssemblyTitle("星眸桌搭")]
#endif

// The account windows use the same local palette as ui/app.css. This code
// only paints native controls. No page script, web storage or device access.
internal static class Night {
    // Do not let the JIT sample virtualized DPI just because a later branch
    // mentions a color or the embedded font. The host establishes DPI first.
    static Night() {}
    public static readonly bool Contrast=SystemInformation.HighContrast;
    public static readonly Color Background=Contrast?SystemColors.Window:Color.Black;
    public static readonly Color Card=Contrast?SystemColors.Control:Color.FromArgb(25,25,25);
    public static readonly Color Field=Contrast?SystemColors.Control:Color.FromArgb(43,43,46);
    public static readonly Color Ink=Contrast?SystemColors.WindowText:Color.FromArgb(246,246,247);
    public static readonly Color Muted=Contrast?SystemColors.ControlText:Color.FromArgb(174,174,182);
    public static readonly Color Accent=Contrast?SystemColors.HotTrack:Color.FromArgb(105,179,255);
    public static readonly Color Blue=Contrast?SystemColors.Highlight:Color.FromArgb(12,122,239);
    public static readonly Color Selected=Contrast?SystemColors.HighlightText:Color.White;
    public static readonly Color Warn=Contrast?SystemColors.HotTrack:Color.FromArgb(255,188,104);
    public static readonly Color Red=Contrast?SystemColors.HotTrack:Color.FromArgb(255,113,112);
    public static readonly Color Line=Contrast?SystemColors.WindowText:Color.FromArgb(60,60,64);
    public static readonly Color Disabled=Contrast?SystemColors.GrayText:Color.FromArgb(146,146,152);
    [System.Runtime.InteropServices.DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr h,int key,ref int value,int size);
    // Windows Explorer extracts the PE icon. Forms and NotifyIcon select
    // their own DPI-sized frames from the same embedded ICO instead of the
    // generic .NET application icon. The caller owns the returned clone.
    public static Icon Brand(int pixels){
        using(var data=typeof(Night).Assembly.GetManifestResourceStream("Orbit.Brand")){
            if(data==null)return null; // headless component tests
            using(var icon=new Icon(data,pixels,pixels))return (Icon)icon.Clone();
        }
    }
    public static void Apply(Form form){
        var icon=Brand(SystemInformation.IconSize.Width);
        if(icon!=null){
            form.Icon=icon;form.ShowIcon=true;
            form.Disposed+=(s,e)=>icon.Dispose();
        }
        form.BackColor=Background;form.ForeColor=Ink;
        if(Contrast)return;
        form.HandleCreated+=(s,e)=>{
            try{
                int yes=1;
                if(DwmSetWindowAttribute(form.Handle,20,ref yes,4)!=0)DwmSetWindowAttribute(form.Handle,19,ref yes,4);
            }catch(DllNotFoundException){}catch(EntryPointNotFoundException){}
        };
    }
    static readonly Lazy<float> scale=new Lazy<float>(ReadScale);
    static float ReadScale(){
        using(var g=Graphics.FromHwnd(IntPtr.Zero))return Math.Max(1f,g.DpiX/96f);
    }
    public static int Px(int value){return (int)Math.Round(value*scale.Value);}
    public static void Place(Control c,int x,int y,int w,int h){
        c.SetBounds(Px(x),Px(y),Px(w),Px(h));
    }
    // Non-designer forms create their controls *after* AutoScaleMode is
    // assigned. Lay out their logical rectangles once, with point fonts left
    // intact. Keep secondary state changes in the same coordinate system.
    static void SizeChildren(Control parent){
        parent.SuspendLayout();
        foreach(Control c in parent.Controls){
            if(c is Panel)SizeChildren(c);
            if(c.Dock==DockStyle.None)Place(c,c.Left,c.Top,c.Width,c.Height);
        }
        parent.ResumeLayout(false);
    }
    public static void FinishLayout(Form form){
        var size=new Size(Px(form.ClientSize.Width),Px(form.ClientSize.Height));
        SizeChildren(form);
        form.ClientSize=size;
        form.PerformLayout();
        form.Shown+=(s,e)=>{
            var area=Screen.FromControl(form).WorkingArea;
            if(form.Height<=area.Height-20 && form.Width<=area.Width-20)return;
            var current=form.ClientSize;
            form.AutoScroll=true;form.AutoScrollMinSize=current;
            form.Height=Math.Min(area.Height-20,form.Height);form.Width=Math.Min(area.Width-20,form.Width);
            form.Left=Math.Max(area.Left+8,Math.Min(form.Left,area.Right-form.Width-8));
            form.Top=Math.Max(area.Top+8,Math.Min(form.Top,area.Bottom-form.Height-8));
        };
    }
    public static void Badge(Control parent,int x,int y,int side){
        using(var source=Brand(Px(side))){
            if(source==null)return;
            var img=source.ToBitmap();
            var mark=new PictureBox{Image=img,SizeMode=PictureBoxSizeMode.Zoom,TabStop=false,AccessibleName="星眸桌搭"};
            mark.SetBounds(x,y,side,side);
            mark.Disposed+=(s,e)=>img.Dispose();
            parent.Controls.Add(mark);
        }
    }
    // Keep the native combo box drop list, selection model, keyboard and
    // accessibility integration. Paint the collapsed row and its placeholder.
    public sealed class Picker : ComboBox {
        public Picker(){
            DrawMode=DrawMode.OwnerDrawFixed;DropDownStyle=ComboBoxStyle.DropDownList;
            FlatStyle=FlatStyle.Flat;ItemHeight=Px(32);
            SetStyle(ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.ResizeRedraw,true);
            Cursor=Cursors.Hand;
        }
        protected override void OnSelectedIndexChanged(EventArgs e){base.OnSelectedIndexChanged(e);Invalidate();}
        protected override void OnGotFocus(EventArgs e){base.OnGotFocus(e);Invalidate();}
        protected override void OnLostFocus(EventArgs e){base.OnLostFocus(e);Invalidate();}
        protected override void OnDrawItem(DrawItemEventArgs e){
            if(e.Index<0 || e.Index>=Items.Count)return;
            bool chosen=(e.State&DrawItemState.Selected)!=0;
            using(var b=new SolidBrush(chosen?Blue:Field))e.Graphics.FillRectangle(b,e.Bounds);
            var r=e.Bounds;r.Inflate(-Px(10),0);
            TextRenderer.DrawText(e.Graphics,GetItemText(Items[e.Index]),Font,r,chosen?Selected:Ink,
                TextFormatFlags.NoPrefix|TextFormatFlags.SingleLine|TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis);
        }
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            g.Clear(Parent==null?Card:Parent.BackColor);
            var r=new Rectangle(1,1,Width-2,Height-2);
            Fill(g,r,Px(10),Field);
            if(Contrast||Focused)Border(g,r,Px(10),Accent,Px(1));
            string value=SelectedIndex<0?"请选择手环":GetItemText(SelectedItem);
            var bounds=new Rectangle(Px(10),0,Width-Px(50),Height);
            TextRenderer.DrawText(g,value,Font,bounds,!Enabled?Disabled:SelectedIndex<0?Muted:Ink,
                TextFormatFlags.NoPrefix|TextFormatFlags.SingleLine|TextFormatFlags.VerticalCenter|TextFormatFlags.EndEllipsis);
            int x=Width-Px(20),y=Height/2;
            using(var pen=new Pen(Enabled?Accent:Disabled,Px(2))){
                pen.StartCap=pen.EndCap=LineCap.Round;pen.LineJoin=LineJoin.Round;
                g.DrawLines(pen,new[]{new Point(x-Px(5),y-Px(2)),new Point(x,y+Px(3)),new Point(x+Px(5),y-Px(2))});
            }
        }
    }
    // The font remains private to this process. GDI draws TextRenderer/controls,
    // while GDI+ requires an in-memory family for Font and custom painting.
    [System.Runtime.InteropServices.DllImport("gdi32.dll")]
    static extern IntPtr AddFontMemResourceEx(IntPtr buffer,uint length,IntPtr reserved,ref uint fonts);
    static readonly System.Drawing.Text.PrivateFontCollection faceSet=new System.Drawing.Text.PrivateFontCollection();
    static IntPtr fontMemory,fontHandle;
    static readonly FontFamily embedded=ReadFace();
    static FontFamily ReadFace(){
        try {
            using(var stream=typeof(Night).Assembly.GetManifestResourceStream("Orbit.MiSans")){
                if(stream==null || stream.Length!=8122324)return null;
                var bytes=new System.IO.BinaryReader(stream).ReadBytes((int)stream.Length);
                if(bytes.Length!=stream.Length)return null;
                // AddMemoryFont requires valid backing memory for the lifetime of
                // the collection. Both registrations are released at process exit.
                fontMemory=System.Runtime.InteropServices.Marshal.AllocHGlobal(bytes.Length);
                System.Runtime.InteropServices.Marshal.Copy(bytes,0,fontMemory,bytes.Length);
                uint count=0;
                fontHandle=AddFontMemResourceEx(fontMemory,(uint)bytes.Length,IntPtr.Zero,ref count);
                if(fontHandle==IntPtr.Zero || count==0)return null;
                faceSet.AddMemoryFont(fontMemory,bytes.Length);
                foreach(var f in faceSet.Families)
                    if(f.Name.StartsWith("MiSans",StringComparison.OrdinalIgnoreCase))return f;
            }
        }catch(ArgumentException){}catch(System.Runtime.InteropServices.ExternalException){}
        return null;
    }
    public static bool EmbeddedFont {get{return embedded!=null;}}
    public static Font Type(float size=10.25f,bool strong=false){
        var style=strong?FontStyle.Bold:FontStyle.Regular;
        if(embedded!=null)return new Font(embedded,size,style,GraphicsUnit.Point);
        return new Font("Microsoft YaHei UI",size,style,GraphicsUnit.Point);
    }
    static GraphicsPath Outline(RectangleF r,float radius) {
        var p=new GraphicsPath();
        float d=Math.Min(Math.Min(r.Width,r.Height),radius*2);
        if(d<1){p.AddRectangle(r);return p;}
        p.AddArc(r.X,r.Y,d,d,180,90);p.AddArc(r.Right-d,r.Y,d,d,270,90);
        p.AddArc(r.Right-d,r.Bottom-d,d,d,0,90);p.AddArc(r.X,r.Bottom-d,d,d,90,90);
        p.CloseFigure();return p;
    }
    public static void Fill(Graphics g,RectangleF rect,float radius,Color c){
        using(var p=Outline(rect,radius))using(var brush=new SolidBrush(c))g.FillPath(brush,p);
    }
    public static void Border(Graphics g,RectangleF rect,float radius,Color c,float width){
        using(var p=Outline(rect,radius))using(var pen=new Pen(c,width))g.DrawPath(pen,p);
    }
    public static int Length(string text,Font font,int width){
        return TextRenderer.MeasureText(text,font,new Size(Math.Max(30,width),0),TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix).Height+4;
    }
    public sealed class Surface : Panel {
        public Surface(){
            DoubleBuffered=true;BackColor=Card;ForeColor=Ink;
        }
        protected override void OnPaintBackground(PaintEventArgs e){
            var g=e.Graphics;
            g.Clear(Parent==null?Background:Parent.BackColor);
            g.SmoothingMode=SmoothingMode.AntiAlias;
            Fill(g,ClientRectangle,Math.Max(8,Font.Height),BackColor);
        }
        protected override void OnSizeChanged(EventArgs e){
            base.OnSizeChanged(e);Invalidate();
        }
    }
    public sealed class Capsule : Button {
        readonly bool primary;
        bool hot,down;
        public Capsule():this(false){}
        public Capsule(bool positive){
            primary=positive;FlatStyle=FlatStyle.Flat;FlatAppearance.BorderSize=0;
            BackColor=positive?Blue:Field;ForeColor=positive?Selected:Ink;
            SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.ResizeRedraw,true);
            UseVisualStyleBackColor=false;Cursor=Cursors.Hand;UseMnemonic=false;
        }
        protected override void OnMouseEnter(EventArgs e){base.OnMouseEnter(e);hot=true;Invalidate();}
        protected override void OnMouseLeave(EventArgs e){base.OnMouseLeave(e);hot=down=false;Invalidate();}
        protected override void OnMouseDown(MouseEventArgs e){base.OnMouseDown(e);down=true;Invalidate();}
        protected override void OnMouseUp(MouseEventArgs e){base.OnMouseUp(e);down=false;Invalidate();}
        protected override void OnEnabledChanged(EventArgs e){base.OnEnabledChanged(e);down=false;Invalidate();}
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            g.Clear(Parent==null?Background:Parent.BackColor);
            var bg=Enabled?BackColor:primary?(Contrast?Card:Color.FromArgb(16,44,76)):Card;
            if(Enabled && !Contrast && hot)bg=down?ControlPaint.Dark(bg,.08f):ControlPaint.Light(bg,.11f);
            var rect=new RectangleF(1,1,Width-2,Height-2);
            Fill(g,rect,Height/2f,bg);
            if(Contrast || (Focused && ShowFocusCues))
                Border(g,rect,Height/2f,primary?Selected:Accent,2);
            TextRenderer.DrawText(g,Text,Font,ClientRectangle,Enabled?ForeColor:Disabled,
                TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix|TextFormatFlags.SingleLine);
        }
    }
    // Keep actual CheckBox semantics, including Tab, Space, accessibility,
    // and checked-state invalidation when the user changes a selection.
    public sealed class Choice : CheckBox {
        readonly bool toggle;
        public Choice():this(false){}
        public Choice(bool asSwitch) {
            toggle=asSwitch;
            UseMnemonic=false;Cursor=Cursors.Hand;AutoSize=false;
            SetStyle(ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.AllPaintingInWmPaint|ControlStyles.ResizeRedraw,true);
        }
        public int Inset {get{return (int)Math.Ceiling(Font.Height*(toggle?3.32:1.57));}}
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            var ink=Enabled?ForeColor:Disabled;
            var track=Checked?(Enabled?Blue:Color.FromArgb(40,76,112)):Line;
            float unit=Font.Height,edge=toggle?1.24f*unit:.99f*unit;
            var box=new RectangleF(toggle?Width-edge*1.83f-3:3,(Height-edge)*.5f,toggle?edge*1.83f:edge,edge);
            if(toggle){
                Fill(g,box,edge,track);
                float gap=edge*.16f;
                using(var light=new SolidBrush(Enabled?Selected:Disabled))
                    g.FillEllipse(light,Checked?box.Right-edge+gap:box.X+gap,box.Y+gap,edge-2*gap,edge-2*gap);
            }else if(Checked){
                Fill(g,box,edge*.32f,track);
                using(var pen=new Pen(Selected,Math.Max(2f,edge*.10f))){
                    pen.StartCap=pen.EndCap=LineCap.Round;pen.LineJoin=LineJoin.Round;
                    g.DrawLines(pen,new[]{new PointF(box.X+edge*.23f,box.Y+edge*.51f),
                        new PointF(box.X+edge*.43f,box.Y+edge*.71f),new PointF(box.X+edge*.78f,box.Y+edge*.31f)});
                }
            }else Border(g,box,edge*.32f,Enabled?Muted:Line,Math.Max(1.4f,edge*.063f));
            var label=new Rectangle(toggle?1:Inset,0,Width-Inset-2,Height);
            TextRenderer.DrawText(g,Text,Font,label,ink,TextFormatFlags.Left|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix|TextFormatFlags.WordBreak);
            if(Focused&&ShowFocusCues)ControlPaint.DrawFocusRectangle(g,new Rectangle(0,0,Width-1,Height-1),Accent,BackColor);
        }
    }
    public sealed class Steps : Control {
        readonly string[] names;
        int step=1;
        bool warn;
        public Steps(params string[] values) {
            names=values;TabStop=false;AccessibleRole=AccessibleRole.StaticText;
            SetStyle(ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.AllPaintingInWmPaint|ControlStyles.ResizeRedraw,true);
            UpdateStep(1);
        }
        public void UpdateStep(int index,bool problem=false) {
            step=Math.Max(1,Math.Min(names.Length,index));warn=problem;
            AccessibleName=string.Format("第 {0} 步，共 {1} 步，{2}",step,names.Length,names[step-1]);
            Invalidate();
        }
        protected override void OnPaint(PaintEventArgs e){
            var g=e.Graphics;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            int n=names.Length, gap=Math.Max(4,Font.Height/3);
            float width=(Width-(n-1)*gap)/(float)n;
            float height=Math.Max(3,Font.Height*.18f);
            for(int i=0;i<n;i++){
                bool current=i==step-1;
                var color=warn&&current?Warn:i<step?Accent:Muted;
                var bar=warn&&current?Warn:i<step?Blue:Line;
                float x=i*(width+gap);
                var area=new Rectangle((int)x,0,(int)width,Height-(int)height-gap);
                TextRenderer.DrawText(g,names[i],Font,area,color,TextFormatFlags.NoPrefix|
                    TextFormatFlags.SingleLine|TextFormatFlags.VerticalCenter|TextFormatFlags.Left);
                Fill(g,new RectangleF(x,Height-height-1,width,height),height,bar);
            }
        }
    }
}
