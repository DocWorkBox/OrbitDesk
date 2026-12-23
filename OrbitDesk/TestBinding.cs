// WinForms surface only, no WebView, profile, account, hardware or clipboard.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Windows.Forms;

internal static class TestBinding {
    static int count;
    static void Check(bool value,string condition){
        ++count;if(!value)throw new InvalidDataException(condition);
    }
    static void Geometry(BindingHeader h){
        h.PerformLayout();
        foreach(Control c in h.Controls){
            Check(c.Left>=0 && c.Right<=h.ClientSize.Width && c.Top>=0 && c.Bottom<=h.ClientSize.Height,c.Name+" outside");
            foreach(Control other in h.Controls)
                if(c!=other)Check(!c.Bounds.IntersectsWith(other.Bounds),c.Name+" "+c.Bounds+" overlaps "+other.Name+" "+other.Bounds);
            if(c is Label){
                Size size=TextRenderer.MeasureText(c.Text,c.Font,new Size(c.Width,0),
                    TextFormatFlags.NoPrefix|TextFormatFlags.WordBreak);
                Check(c.Height>=size.Height,c.Name+" clipped");
            }
            if(c is Button)Check(c.Width>TextRenderer.MeasureText(c.Text,c.Font).Width,c.Name+" narrow");
            if(c is CheckBox)Check(c.Height>=TextRenderer.MeasureText(c.Text,c.Font,new Size(c.Width-27,0),
                TextFormatFlags.WordBreak|TextFormatFlags.NoPrefix).Height,c.Name+" clipped");
        }
    }
    static void Capture(BindingHeader h,string name){
        using(var bmp=new Bitmap(h.Width,h.Height)){
            h.DrawToBitmap(bmp,h.ClientRectangle);
            bmp.Save(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Bind-"+name+".png"),ImageFormat.Png);
        }
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] static int Main(){
        try{
            SetProcessDPIAware();Application.EnableVisualStyles();
            using(var h=new BindingHeader("01AF")){
                Check(!h.Consent.Enabled && !h.Bind.Enabled,"startup");
                Check(h.Nickname.Text=="" && h.Home.Text=="返回 Dots" && h.Bind.Text=="绑定 Dot","copy");
                foreach(int width in new[]{760,983,1210,1480}){
                    h.Width=width;
                    foreach(string flag in new[]{"OPENING","SIGN_IN","NAME_REQUIRED","SELECT_DOT","PHONE_ONLY","WAIT_HEADER","ERROR","SAVE_ERROR","VERIFYING","VERIFIED","NAME_ONLY"}){
                        h.ShowState(flag,null);Geometry(h);
                        Check(!h.Consent.Enabled&&!h.Bind.Enabled,flag+" cannot bind without target");
                    }
                }
                h.Width=982;
                h.ShowState("NAME_REQUIRED",null);
                Check(h.Status.Text.Contains("昵称"),"give reason");Capture(h,"start");
                h.Nickname.Text="青禾";
                h.ShowState("PHONE_ONLY",null);Check(!h.Consent.Enabled&&!h.Bind.Enabled,"wrong name");
                h.ShowState("VERIFIED","a");Check(h.Consent.Enabled&&!h.Bind.Enabled,"needs approval");
                h.Consent.Checked=true;
                Check(h.CanSubmit("a")&&!h.CanSubmit("b")&&!h.CanSubmit(null),"single selection");
                h.ShowState("VERIFIED","a");Check(h.Consent.Checked&&h.Bind.Enabled,"match persists");
                Geometry(h);Capture(h,"matched");
                h.ShowState("VERIFIED","b");Check(!h.Consent.Checked&&!h.Bind.Enabled,"target changed");
                h.Consent.Checked=true;h.Nickname.Text="青叶";
                Check(!h.Consent.Checked&&!h.Bind.Enabled&&!h.Consent.Enabled&&!h.CanSubmit("b"),"name changed");
                h.ShowState("NAME_ONLY","b");Check(h.Consent.Enabled&&!h.Bind.Enabled,"name only");
                h.Consent.Checked=true;Check(h.Status.Text.Contains("通话"),"warn on missing call");
                h.ShowState("SIGN_IN",null);Check(!h.Bind.Enabled&&!h.Consent.Checked,"login");
                h.ShowState("PHONE_ONLY","b");Check(!h.Consent.Enabled&&!h.Bind.Enabled,"no name");
                h.ShowState("VERIFIED","b");h.Consent.Checked=true;h.Saving(true);
                Check(!h.Bind.Enabled && !h.Home.Enabled && !h.Consent.Enabled && !h.Nickname.Enabled,"single submit");
                h.Saving(false);h.ShowState("SAVE_ERROR",null);
                Check(!h.Bind.Enabled && !h.Consent.Checked && h.Nickname.Enabled,"failed re-approval");
                h.Nickname.Text="";h.ShowState("VERIFIED","a");
                Check(!h.Consent.Enabled&&!h.CanSubmit("a"),"empty name");
            }
            Console.WriteLine("BINDING_OK "+count);return 0;
        }catch(Exception e){Console.Error.WriteLine(e.Message);return 1;}
    }
}
