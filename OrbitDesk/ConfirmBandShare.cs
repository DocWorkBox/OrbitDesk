using System;
using System.Drawing;
using System.Text.RegularExpressions;
using System.Windows.Forms;

// Private owner confirmation. No WebView, URI activation, clipboard polling,
// camera, screen reads, other-client profile access, or automatic pairing.
sealed class ConfirmBandShare : Form {
    readonly TextBox address=new TextBox(),manual=new TextBox();
    readonly Label note=new Label(),device=new Label();
    readonly CheckBox remember=new Night.Choice(true),owner=new Night.Choice(),launch=new Night.Choice(true);
    readonly Button choose=new Night.Capsule(),ok=new Night.Capsule(true),cancel=new Night.Capsule(),reset=new Night.Capsule();
    readonly string selected;
    string imported;
    bool changing;
    internal string Target {get;private set;}
    internal string Grant {get;private set;}
    internal bool Remember {get;private set;}
    internal bool Launch {get;private set;}

    static string Explain(ShareStatus value){
        switch(value){
            case ShareStatus.WrongDevice:return "分享码与目标手环不同。请核对所选设备或蓝牙地址。";
            case ShareStatus.WrongModel:return "型号不匹配。仅支持小米手环 9 NFC，不能使用 Pro 或 Active。";
            case ShareStatus.Many:return "检测到多张码。请只选择这一台的分享码。";
            case ShareStatus.NotFound:return "未识别到二维码。请使用正面、完整且清晰的 PNG。";
            case ShareStatus.BadImage:return "请选本地磁盘上的普通 PNG。最大 4 MB，建议只保留码和白边。";
            default:return "不是兼容的单台设备分享码。手环的下载码、登录码均不适用。";
        }
    }
    static bool Key(string value){return Regex.IsMatch(value,@"\A[0-9a-fA-F]{32}\z");}
    internal static string Address(string value){
        if(String.IsNullOrEmpty(value)||!Regex.IsMatch(value,@"\A(?:[0-9A-Fa-f]{12}|(?:[0-9A-Fa-f]{2}:){5}[0-9a-fA-F]{2}|(?:[0-9A-Fa-f]{2}-){5}[0-9a-fA-F]{2})\z"))return null;
        string clean=value.Replace(":","").Replace("-","").ToLowerInvariant();
        return clean=="000000000000"||clean=="ffffffffffff"?null:clean;
    }
    internal static string Scope(string selected,string typed){
        if(!String.IsNullOrEmpty(selected))
            return Regex.IsMatch(selected,@"\A[a-f0-9]{16}\z")?selected:null;
        string a=Address(typed);
        return a==null?null:BandVault.Identifier(Convert.ToInt64(a,16));
    }
    // A user can paste a complete device share directly into the masked field.
    // Parse it as local input. The share is never the source of target selection.
    internal static ShareStatus TypedGrant(string value,string selected,string typed,out string grant){
        grant=null;
        string target=Scope(selected,typed);
        if(target==null || String.IsNullOrEmpty(value) || value.Length>1024)return ShareStatus.Invalid;
        if(Key(value)){
            grant=value+(String.IsNullOrEmpty(selected)?"."+Address(typed):"");
            return ShareStatus.Match;
        }
        return BandShare.Parse(value,target,out grant);
    }
    void Add(Control item,string title,int left,int top,int width,int height){
        item.Text=title;item.SetBounds(left,top,width,height);Controls.Add(item);
    }
    internal ConfirmBandShare(string id,bool observe){
        selected=id;
        Text="星眸桌搭 · 本机导入授权";
        Font=Night.Type(10f);
        AutoScaleMode=AutoScaleMode.None;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=MinimizeBox=false;
        StartPosition=FormStartPosition.CenterParent;ClientSize=new Size(586,484);
        Night.Apply(this);
        foreach(var edit in new[]{address,manual}){
            edit.BackColor=Night.Field;edit.ForeColor=Night.Ink;edit.BorderStyle=BorderStyle.FixedSingle;
        }
        var title=new Label{Font=new Font(Font.FontFamily,13,FontStyle.Bold),ForeColor=Night.Ink};
        Add(title,"使用已有授权",24,19,472,35);
        Night.Badge(this,518,16,40);
        Add(new Label{ForeColor=Night.Muted},"仅在本机验证一只小米手环 9 NFC，请勿提供密码或验证码。",24,62,540,30);
        Add(device,"",24,103,String.IsNullOrEmpty(selected)?257:530,36);
        address.MaxLength=18;address.AccessibleName="本人的手环蓝牙地址";
        Add(address,"",290,100,263,30);
        address.Visible=String.IsNullOrEmpty(selected);
        Add(new Label(),"授权码或分享链接",24,148,164,28);
        manual.MaxLength=1025;manual.UseSystemPasswordChar=true;manual.AccessibleName="32 位设备授权码或本人手环的单台设备分享链接";
        Add(manual,"",190,144,363,32);
        Add(choose,"或选取单台设备分享码 PNG",24,188,251,39);
        Add(reset,"清空输入",294,188,115,39);
        note.ForeColor=Night.Muted;note.AutoEllipsis=true;
        Add(note,"",24,241,538,52);
        Add(launch,"验证后打开已安装的桌宠并联动"+(observe?"，隐藏后等待返回":"，意外隐藏时允许尝试重开"),24,294,542,30);
        Add(remember,"仅在成功后为当前 Windows 用户加密保存授权和回连地址",24,329,535,30);
        Add(owner,"这是我的手环 9 NFC。我核对了目标，允许本次蓝牙直连和系统配对",24,364,550,39);
        Add(cancel,"取消",303,422,104,39);
        Add(ok,"验证连接",420,422,135,39);
        cancel.DialogResult=DialogResult.Cancel;CancelButton=cancel;
        owner.CheckedChanged+=(s,e)=>RefreshState();
        launch.Checked=true;
        launch.CheckedChanged+=(s,e)=>{owner.Checked=false;RefreshState();};
        remember.CheckedChanged+=(s,e)=>{owner.Checked=false;RefreshState();};
        address.TextChanged+=(s,e)=>{if(!changing)ClearChoice(true);};
        manual.TextChanged+=(s,e)=>{if(!changing)ClearChoice(false);};
        reset.Click+=(s,e)=>ClearChoice(true);
        choose.Click+=(s,e)=>ChooseFile();
        ok.Click+=(s,e)=>Approve();
        FormClosed+=(s,e)=>{changing=true;imported=null;manual.Clear();manual.ClearUndo();address.Clear();address.ClearUndo();};
        RefreshState();
        Night.FinishLayout(this);
    }
    void ClearChoice(bool clear){
        changing=true;imported=null;
        if(clear){manual.Clear();manual.ClearUndo();}
        owner.Checked=false;changing=false;RefreshState();
    }
    void RefreshState(){
        if(changing)return;
        string target=Scope(selected,address.Text);
        string unused;
        ShareStatus typed=TypedGrant(manual.Text,selected,address.Text,out unused);
        unused=null;
        bool ready=target!=null && (imported!=null || typed==ShareStatus.Match);
        device.Text=String.IsNullOrEmpty(selected)?"手环蓝牙地址（系统信息）":"所选手环的本机标识   "+selected.Substring(10).ToUpperInvariant();
        manual.Enabled=imported==null && target!=null;
        choose.Enabled=target!=null;
        owner.Enabled=ready;
        ok.Text=launch.Checked?"验证并联动":"验证连接";
        ok.Enabled=ready && owner.Checked;
        note.Text=target==null?"没搜到手环时，可从手环「设置 → 关于」核对蓝牙地址。不要切换连接。":
            imported!=null?"已在本机核对分享码，目标匹配。还未验证连接。原文件仍在原处。":
            manual.TextLength==0?"可输入 32 位授权码、粘贴单台设备分享链接或选择 PNG。仅在本机识别。剪贴板可能保留链接，勿发给他人。":
            typed==ShareStatus.Match?(Key(manual.Text)?"授权码格式正确。还未验证连接。":"分享链接与目标匹配。还未验证连接。链接含授权，剪贴板可能保留副本。"):
            typed==ShareStatus.Invalid?"请核对 32 位授权码或完整的单台设备分享链接。不接收登录码和下载链接。":Explain(typed);
    }
    void ChooseFile(){
        if(ActiveForm!=this || !ContainsFocus)return;
        ClearChoice(true);
        string chosen=Scope(selected,address.Text);
        if(chosen==null)return;
        using(var dlg=new OpenFileDialog{Filter="私人单台设备分享码 PNG|*.png",Multiselect=false,
            Title="只选本人这只手环的设备分享码",CheckFileExists=true,CheckPathExists=true,DereferenceLinks=false,
            RestoreDirectory=true,ValidateNames=true}){
            if(dlg.ShowDialog(this)!=DialogResult.OK || IsDisposed || !Visible)return;
            string credential;
            var result=BandShare.FromFile(dlg.FileName,chosen,out credential);
            if(result!=ShareStatus.Match){note.Text=Explain(result);return;}
            if(Scope(selected,address.Text)!=chosen)return;
            imported=credential;RefreshState();
        }
    }
    void Approve(){
        var id=Scope(selected,address.Text);
        if(ActiveForm!=this || !ContainsFocus || !owner.Checked || !ok.Enabled || id==null || changing)return;
        string grant=imported;
        if(grant==null){
            if(TypedGrant(manual.Text,selected,address.Text,out grant)!=ShareStatus.Match || grant==null)return;
        }
        if(grant.Length==45 && BandVault.Identifier(Convert.ToInt64(grant.Substring(33),16))!=id)return;
        Target=id;Grant=grant;Remember=remember.Checked;Launch=launch.Checked;
        DialogResult=DialogResult.OK;
    }
    internal string Consume(){
        string secret=Grant;
        Grant=null;return secret;
    }
}
