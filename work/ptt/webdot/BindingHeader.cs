using System;
using System.Drawing;
using System.Windows.Forms;

// Native authorization controls always sit outside the official WebView.
// They own the typed nickname, active selection, and one-use confirmation.
internal sealed class BindingHeader : Panel {
    public readonly TextBox Nickname=new TextBox{Name="nickname",AccessibleName="Dot 昵称",MaxLength=64,TabIndex=0};
    public readonly Button Home=new Night.Capsule{Name="home",Text="返回 Dots",TabIndex=1};
    public readonly CheckBox Consent=new Night.Choice{Name="consent",TabIndex=2,Enabled=false,UseMnemonic=false};
    public readonly Button Bind=new Night.Capsule(true){Name="bind",Text="绑定 Dot",TabIndex=3,Enabled=false};
    public readonly Label Status=new Label{Name="status",UseMnemonic=false,TextAlign=ContentAlignment.MiddleLeft};
    readonly Label title=new Label{Name="title",Text="Dot 昵称",TextAlign=ContentAlignment.MiddleLeft};
    readonly Label caption=new Label{Name="caption",Text="连接个人 Dot",TextAlign=ContentAlignment.MiddleLeft};
    readonly Label note=new Label{Name="note",Text="在本机检测唤醒词。近音也可能触发，通话语音会发送给 ChatGPT。可随时停止待机。"};
    readonly Night.Steps steps=new Night.Steps("登录","核对昵称","授权");
    string target,flag="OPENING";
    bool busy,arranging,prepared,vertical,complete;
    float scale;
    Rectangle inputBox;
    int Px(int n){return (int)Math.Round(n*scale);}
    public BindingHeader(string suffix){
        using(var screen=Graphics.FromHwnd(IntPtr.Zero))scale=Math.Max(1f,screen.DpiX/96f);
        Font=Night.Type(10.25f);BackColor=Night.Background;ForeColor=Night.Ink;
        SetStyle(ControlStyles.OptimizedDoubleBuffer|ControlStyles.ResizeRedraw,true);
        note.Font=Night.Type(9.25f);note.ForeColor=Night.Muted;
        steps.Font=Night.Type(9.5f);
        title.Font=Night.Type(10.25f,true);
        caption.Font=Night.Type(16f,true);
        Status.AccessibleName="绑定进度";
        Status.AccessibleRole=AccessibleRole.StaticText;
        Consent.Text="允许自动呼叫此 Dot，并使用桌搭 "+suffix+" 的麦克风和扬声器。";
        Nickname.BackColor=Night.Field;Nickname.ForeColor=Night.Ink;
        Nickname.BorderStyle=BorderStyle.None;
        Nickname.GotFocus+=(s,e)=>Invalidate();
        Nickname.LostFocus+=(s,e)=>Invalidate();
        Nickname.TextChanged+=(s,e)=>ShowState(Nickname.Text.Trim()==""?"NAME_REQUIRED":"VERIFYING",null);
        Consent.CheckedChanged+=(s,e)=>RefreshState();
        Controls.AddRange(new Control[]{caption,steps,title,Nickname,Home,Status,Consent,Bind,note});
        prepared=true;
        Width=990;
        RefreshState();
    }

    public void ShowState(string state,string link){
        if(complete)return;
        string next=(state=="VERIFIED" || state=="NAME_ONLY") && !String.IsNullOrWhiteSpace(Nickname.Text)
              && !String.IsNullOrWhiteSpace(link)?link:null;
        flag=state;
        if(next!=target || next==null)Consent.Checked=false;
        target=next;
        RefreshState();
    }

    public void Saving(bool progress){
        busy=progress;Nickname.Enabled=Home.Enabled=!busy;
        RefreshState();
    }

    public bool CanSubmit(string link){
        return !complete && link!=null && link==target && Consent.Checked && !String.IsNullOrWhiteSpace(Nickname.Text);
    }

    public void Finish(){
        complete=true;busy=false;target=null;
        Nickname.ReadOnly=true;Nickname.Enabled=true;
        Bind.Text="已绑定";Home.Enabled=false;
        RefreshState();
    }
    string MessageForState(){
        if(complete)return "已在这台电脑上绑定 Dot。现在可以回到桌搭设置通话。";
        if(busy)return "正在重新核对当前对话，并保存到这台电脑…";
        switch(flag){
            case "SIGN_IN":return "请在 ChatGPT 官方页面登录，然后打开要绑定的个人 Dot。";
            case "OPENING":return "正在打开 Dots。登录后，选择要绑定的个人 Dot。";
            case "NAME_REQUIRED":return "打开个人 Dot，把对话顶部的昵称填入输入框。";
            case "PHONE_ONLY":return "找到通话入口了。请核对输入的昵称和对话顶部的名字。";
            case "VERIFYING":return "正在核对当前对话的昵称…";
            case "NAME_ONLY":return "昵称已匹配，暂未发现通话入口。可先绑定，通话前会再次检查。";
            case "VERIFIED":return Consent.Checked?"已确认授权。点「绑定 Dot」保存到这台电脑。":"昵称和通话入口已匹配。请核对当前对话，再勾选授权。";
            case "SAVE_ERROR":return "保存未完成。请重新填写昵称，或点「返回 Dots」重试。";
            case "ERROR":return "页面加载失败。请点「返回 Dots」重试。";
            case "UNAVAILABLE":return "无法启动内嵌窗口。请检查 WebView2 后重新打开绑定页。";
            case "WAIT_HEADER":return "昵称尚未匹配。请打开个人 Dot，核对填写的名字。";
            default:return "打开个人 Dot，填写对话顶部显示的昵称。";
        }
    }
    void RefreshState(){
        if(!prepared)return;
        Consent.Enabled=!complete && !busy && target!=null;
        Bind.Enabled=Consent.Enabled && Consent.Checked;
        bool problem=!complete && (flag=="ERROR" || flag=="SAVE_ERROR" || flag=="UNAVAILABLE" || flag=="PHONE_ONLY" || flag=="WAIT_HEADER");
        bool login=flag=="OPENING" || flag=="SIGN_IN" || flag=="ERROR" || flag=="UNAVAILABLE";
        steps.UpdateStep((complete || target!=null || flag=="SAVE_ERROR")?3:login?1:2,problem);
        Status.ForeColor=complete || flag=="VERIFIED"?Night.Accent:problem?Night.Warn:Night.Muted;
        string value=MessageForState();
        if(Status.Text!=value){Status.Text=value;PerformLayout();}
    }
    public void LayoutFor(int width,int height){
        bool side=width>=Px(970) && height>=Px(552);
        if(side!=vertical){vertical=side;Dock=side?DockStyle.Left:DockStyle.Top;}
        if(side)Width=Px(Math.Min(384,Math.Max(326,(int)(width/scale*.319))));
        else if(Dock!=DockStyle.Top)Dock=DockStyle.Top;
        PerformLayout();
    }
    protected override void OnPaint(PaintEventArgs e){
        base.OnPaint(e);
        var g=e.Graphics;
        g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        Night.Fill(g,inputBox,Px(13),Night.Field);
        if(Nickname.Focused || Night.Contrast)Night.Border(g,inputBox,Px(13),Night.Accent,Px(1));
    }
    void PlaceInput(int x,int y,int w,int h){
        inputBox=new Rectangle(x,y,w,h);
        Nickname.SetBounds(x+Px(13),y+(h-Nickname.PreferredHeight)/2,w-Px(26),Nickname.PreferredHeight);
    }
    protected override void OnLayout(LayoutEventArgs e){
        base.OnLayout(e);
        if(!prepared||arranging||ClientSize.Width<220)return;
        arranging=true;
        try{
            int pad=Px(vertical?24:17),gap=Px(10),area=ClientSize.Width-pad*2;
            int row=Math.Max(Px(38),Nickname.PreferredHeight+Px(9));
            int inset=((Night.Choice)Consent).Inset+3;
            if(vertical){
                int y=Px(18);
                caption.SetBounds(pad,y,area,Px(39));
                steps.SetBounds(pad,caption.Bottom+Px(18),area,Px(36));
                title.SetBounds(pad,steps.Bottom+Px(25),area,Px(26));
                PlaceInput(pad,title.Bottom+Px(7),area,Px(45));
                Status.SetBounds(pad,inputBox.Bottom+gap,area,Math.Max(Px(55),Night.Length(Status.Text,Status.Font,area)));
                Consent.SetBounds(pad,Status.Bottom+Px(12),area,Math.Max(Px(54),Night.Length(Consent.Text,Consent.Font,area-inset)));
                int foot=Night.Length(note.Text,note.Font,area);
                int buttonY=Math.Max(Consent.Bottom+Px(18),Math.Min(Px(424),Height-foot-Px(160)));
                Bind.SetBounds(pad,buttonY,area,Px(45));
                Home.SetBounds(pad,Bind.Bottom+gap,area,Px(43));
                note.SetBounds(pad,Math.Max(Home.Bottom+Px(16),Height-foot-Px(23)),area,foot);
            }else{
                int buttonWidth=Math.Max(Px(110),Math.Max(TextRenderer.MeasureText(Home.Text,Home.Font).Width,
                    TextRenderer.MeasureText(Bind.Text,Bind.Font).Width)+2*gap);
                int x=ClientSize.Width-pad-buttonWidth;
                int y=Px(10);
                int label=Math.Max(Px(70),TextRenderer.MeasureText(title.Text,title.Font).Width+gap);
                int name=Math.Max(Px(140),TextRenderer.MeasureText(caption.Text,caption.Font).Width+gap);
                caption.SetBounds(pad,y,name,Px(34));
                steps.SetBounds(caption.Right+gap,y,area-name-gap,Px(33));
                y=caption.Bottom+gap;
                title.SetBounds(pad,y,label,row);
                PlaceInput(title.Right,y,x-title.Right-gap,row);
                Home.SetBounds(x,y,buttonWidth,row);
                Status.SetBounds(pad,y+row+gap,area,Night.Length(Status.Text,Status.Font,area));
                y=Status.Bottom+Px(4);
                int consentWidth=x-pad-gap;
                int consentHeight=Math.Max(row,Night.Length(Consent.Text,Consent.Font,consentWidth-inset));
                Consent.SetBounds(pad,y,consentWidth,consentHeight);
                Bind.SetBounds(x,y+(consentHeight-row)/2,buttonWidth,row);
                note.SetBounds(pad,Consent.Bottom+Px(4),area,Night.Length(note.Text,note.Font,area));
                Height=note.Bottom+Px(11);
            }
            Invalidate();
        }finally{arranging=false;}
    }
}
