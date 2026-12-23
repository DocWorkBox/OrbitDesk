using System;
using System.Drawing;
using System.Windows.Forms;
using System.IO;

// A small native call control. It never hosts web content or listens on a network port.
sealed class CallPanel: Form {
    readonly Label state=new Label(),heading=new Label(),subtitle=new Label(),hint=new Label();
    readonly Button action=new Night.Capsule(true),back=new Night.Capsule();
    readonly Panel content=new Panel();
    readonly Action request,stop;
    readonly bool once;
    bool ready,pending,dialing,acknowledged;
    readonly Color accent=Night.Accent,red=Night.Red;
    protected override bool ShowWithoutActivation{get{return true;}}

    public CallPanel(string name,string device,bool only,Action call,Action hangup){
        once=only;request=call;stop=hangup;
        Font=Night.Type(10f);
        AutoScaleMode=AutoScaleMode.None;
        FormBorderStyle=FormBorderStyle.FixedDialog;
        MaximizeBox=false;MinimizeBox=true;StartPosition=FormStartPosition.CenterScreen;
        Text="星眸桌搭 · Dot 通话";Night.Apply(this);
        ClientSize=new Size(438,260);
        state.SetBounds(24,22,310,24);state.ForeColor=accent;
        state.Font=new Font(Font,FontStyle.Bold);
        heading.SetBounds(22,53,310,44);
        heading.AutoEllipsis=true;heading.UseMnemonic=false;heading.Text=name;
        heading.Font=new Font(Font.FontFamily,20,FontStyle.Bold);
        subtitle.SetBounds(24,102,394,26);
        subtitle.Text="桌搭 "+device+"    /    麦克风与扬声器";
        hint.SetBounds(24,133,390,58);hint.ForeColor=Night.Muted;
        action.SetBounds(206,196,208,42);action.ForeColor=Color.White;
        action.Font=new Font(Font,FontStyle.Bold);
        action.FlatStyle=FlatStyle.Flat;action.FlatAppearance.BorderSize=0;
        action.Click+=(o,e)=>{
            if(!ready||pending||dialing)return;
            RefreshState(false,true,false);
            request();
        };
        back.SetBounds(24,196,166,42);back.FlatStyle=FlatStyle.Flat;back.ForeColor=accent;
        back.FlatAppearance.BorderSize=0;
        back.Click+=(o,e)=>Close();
        content.Dock=DockStyle.Fill;content.Font=Font;content.BackColor=BackColor;content.ForeColor=ForeColor;
        content.Controls.AddRange(new Control[]{state,heading,subtitle,hint,action,back});
        Controls.Add(content);
        CancelButton=back;
        // A newly opened panel has no default action. Enter cannot start a call by accident.
        back.TabIndex=0;action.TabIndex=1;
        Night.Badge(content,350,26,62);
        Night.FinishLayout(this);
        RefreshState(false,false,false);
    }
    public void RefreshState(bool canCall,bool pressed,bool inCall){
        if(!inCall)acknowledged=false;
        ready=canCall;pending=pressed;dialing=inCall;
        action.Enabled=ready && !pending && !dialing;
        action.Visible=!(pending||dialing);
        action.Text="发起通话";action.BackColor=Night.Blue;
        back.Visible=true;
        Night.Place(back,24,196,pending||dialing?390:166,42);
        back.Text=dialing?"挂断通话":pending?"取消呼叫":once?"关闭面板":"返回待机";
        back.ForeColor=pending||dialing?red:accent;
        state.Text=dialing?(acknowledged?"Dot   /   通话界面已打开":"Dot   /   正在请求通话"):
            pending?"Dot   /   正在检查音频":ready?(once?"Dot   /   单次通话":"Dot   /   已就绪"):"Dot   /   正在准备";
        hint.Text=dialing?"接通后语音会发送给 ChatGPT。\r\n关闭窗口或点下方按钮可挂断。":
            pending?"正在检查桌搭和对话。\r\n若设备被占用，本次呼叫会自动取消。":
            (once?"等待时不开麦，两分钟后自动关闭。":"请核对当前个人 Dot 和桌搭。")+
            "\r\n接通后语音将发送给 ChatGPT。";
    }
    public void MarkInterface(){
        if(!dialing||acknowledged)return;
        acknowledged=true;RefreshState(false,true,true);
    }
    protected override void OnFormClosed(FormClosedEventArgs e){
        base.OnFormClosed(e);
        if(once||pending||dialing)stop();
    }
    public static bool Test(string path){
        bool called=false,ended=false;
        using(var sheet=new CallPanel("青禾","0123",true,()=>called=true,()=>ended=true)){
            if(sheet.action.Enabled)return false;
            sheet.RefreshState(true,false,false);
            if(!sheet.action.Enabled || called || ended || sheet.AcceptButton!=null)return false;
            if(path!=null){
                // Render only our own client area, without creating a visible window.
                sheet.Controls.Remove(sheet.content);
                using(var body=sheet.content)
                using(var preview=new Bitmap(sheet.ClientSize.Width,sheet.ClientSize.Height))
                using(var target=new FileStream(path,FileMode.CreateNew,FileAccess.Write)){
                    body.Dock=DockStyle.None;body.Size=sheet.ClientSize;body.CreateControl();
                    body.DrawToBitmap(preview,new Rectangle(Point.Empty,sheet.ClientSize));
                    preview.Save(target,System.Drawing.Imaging.ImageFormat.Png);
                    return !called && !ended;
                }
            }
            sheet.RefreshState(false,true,false);
            if(sheet.action.Enabled || called || ended)return false;
            sheet.RefreshState(false,true,true);sheet.MarkInterface();
            return !called && !ended && sheet.back.Text=="挂断通话";
        }
    }
}
