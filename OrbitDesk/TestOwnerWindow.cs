using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Windows.Forms;
using Map=System.Collections.Generic.Dictionary<string,object>;

static class TestOwnerWindow {
    static void Need(bool v){if(!v)throw new InvalidOperationException("Owner window boundary failure");}
    static void Geometry(Control p){
        foreach(Control c in p.Controls){
            Need(c.Top>=0 && c.Left>=0 && c.Bottom<=p.ClientSize.Height && c.Right<=p.ClientSize.Width);
            foreach(Control other in p.Controls)if(other!=c)Need(!c.Bounds.IntersectsWith(other.Bounds));
            if(c is Label || c is CheckBox){
                Size need=TextRenderer.MeasureText(c.Text,c.Font,new Size(c.Width-(c is CheckBox?28:1),0),
                    TextFormatFlags.NoPrefix|TextFormatFlags.WordBreak);
                if(need.Height>c.Height)throw new InvalidOperationException("Clipped "+c.Text.Substring(0,Math.Min(c.Text.Length,8))+" h="+c.Height+" need="+need.Height);
            }
            if(c is Button)Need(c.Width>=TextRenderer.MeasureText(c.Text,c.Font).Width+6);
            if(c is Panel)Geometry(c);
        }
    }
    static void SelectionTest(bool observe){
        using(var w=new OwnerWindow("","0123456789ab1234",false,observe)){
            var items=OwnerWindow.Choices(new object[]{new Map{{"choice",new string('c',32)},{"suffix","01AF"}}});
            w.ShowSelection(items);
            var p=w.Controls[0];
            Geometry(p);
            CheckBox launch=null,consent=null,save=null;
            Button ok=null;
            ComboBox picked=null;
            foreach(Control item in p.Controls){
                if(item is Button && item.Text=="连接并启动桌宠")ok=(Button)item;
                if(item is Panel)foreach(Control c in item.Controls){
                    if(c is ComboBox)picked=(ComboBox)c;
                    if(c is CheckBox && c.Text.Contains("自动启动"))launch=(CheckBox)c;
                    if(c is CheckBox && c.Text.Contains("加密保存"))save=(CheckBox)c;
                    if(c is CheckBox && c.Text.Contains("已核对"))consent=(CheckBox)c;
                }
            }
            Need(launch!=null && launch.Checked && consent!=null && !consent.Checked && !save.Checked);
            Need(picked!=null && picked.SelectedIndex==-1 && ok!=null && !ok.Enabled);
            picked.SelectedIndex=0;consent.Checked=true;Need(ok.Enabled);
            launch.Checked=false;Need(!ok.Enabled && !consent.Checked && ok.Text=="仅验证手环");
            consent.Checked=true;Need(ok.Enabled);
            save.Checked=true;Need(!ok.Enabled && !consent.Checked);
            launch.Checked=true;consent.Checked=true;Need(ok.Enabled);
            Geometry(p);
        }
    }
    static void Render(bool review){
        using(var w=new OwnerWindow("",review?"0123456789ab1234":"",review)){
            Control p=w.Controls[0];
            w.CreateControl();w.PerformAutoScale();w.PerformLayout();
            p.CreateControl();p.PerformLayout();
            Console.WriteLine("Offscreen "+p.Width+" x "+p.Height);
            Geometry(p);
            Need(w.Result==null);
            Button go=null;
            CheckBox agreement=null;
            foreach(Control item in p.Controls){
                if(item is Button && item.Text=="显示小米二维码")go=(Button)item;
                if(item is Panel)foreach(Control c in item.Controls)if(c is CheckBox)agreement=(CheckBox)c;
            }
            Need(agreement!=null && !agreement.Checked && go!=null && !go.Enabled);
            agreement.Checked=true;Need(go.Enabled);
            agreement.Checked=false;Need(!go.Enabled);
            w.Controls.Remove(p);
            using(p){
                p.BackColor=w.BackColor;p.Font=w.Font;p.ForeColor=w.ForeColor;
                p.CreateControl();p.PerformLayout();
                Need(p.Visible);
                using(var bmp=new Bitmap(p.Width,p.Height)){
                    p.DrawToBitmap(bmp,p.ClientRectangle);
                    Need(bmp.GetPixel(p.Width/2,p.Height/3).GetBrightness()<.42f);
                    Need(agreement is Night.Choice && go is Night.Capsule);
                    bmp.Save(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,review?"review.png":"import.png"),ImageFormat.Png);
                }
            }
        }
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] static int Main(){
        try{return Run();}
        catch(Exception e){
            Console.Error.WriteLine(e.GetType().Name+" "+e.Message+" "+e.StackTrace);
            while(e.InnerException!=null){e=e.InnerException;Console.Error.WriteLine(e.GetType().Name+" "+e.Message);}
            return 1;
        }
    }
    static int Run(){
        SetProcessDPIAware();Application.EnableVisualStyles();
        Need(OwnerWindow.LoginUrl("https://account.xiaomi.com/pass/verify?fake=1"));
        Need(OwnerWindow.LoginUrl("https://c3.account.xiaomi.com/longPolling/login?synthetic=1"));
        Need(!OwnerWindow.LoginUrl("https://c3.account.xiaomi.com/"));
        Need(!OwnerWindow.LoginUrl("https://bad.account.xiaomi.com/longPolling/login"));
        Need(!OwnerWindow.LoginUrl("https://c3.account.xiaomi.com.evil.invalid/longPolling/login"));
        Need(!OwnerWindow.LoginUrl("https://c3.lp.account.xiaomi.com/lp/synthetic"));
        string start="https://c3.account.xiaomi.com/longPolling/login?synthetic=1";
        Need(OwnerWindow.PageFor(start,"https://account.xiaomi.com/pass/serviceLogin?synthetic=1"));
        Need(!OwnerWindow.PageFor(start,"https://ak.account.xiaomi.com/longPolling/login?other=1"));
        Need(!OwnerWindow.PageFor(start,"https://c3.account.xiaomi.com/longPolling/login/../other"));
        Need(OwnerWindow.PageFor(start,"https://c3.account.xiaomi.com/longPolling/confirm"));
        Need(OwnerWindow.PageFor(start,"https://c3.account.xiaomi.com/sts?test=1"));
        Need(!OwnerWindow.PageFor(start,"https://ak.account.xiaomi.com/longPolling/confirm"));
        Need(!OwnerWindow.PageFor(start,"https://evil.invalid/"));
        Need(!OwnerWindow.PageFor(start,"https://c3.account.xiaomi.com/%2e%2e/sts"));
        Need(!OwnerWindow.PageFor(start,"https://c3.account.xiaomi.com:404/longPolling/login"));
        Need(!OwnerWindow.PageFor(start,"https://other@account.xiaomi.com/"));
        Need(OwnerWindow.Phase("QR_REJECTED")=="D10");
        Need(OwnerWindow.Phase("WEB_NAVIGATION")=="D11");
        Need(OwnerWindow.Phase("POLL_REFUSED")=="D12");
        Need(OwnerWindow.Phase("SERVICE_REFUSED")=="D13");
        Need(OwnerWindow.Phase("INVENTORY_REFUSED")=="D14");
        using(var bmp=new Bitmap(260,260))
        using(var stream=new MemoryStream()){
            using(var g=Graphics.FromImage(bmp)){g.Clear(Color.Green);}
            bmp.Save(stream,ImageFormat.Png);
            var wireImage=new Map{{"event","qr"},{"png",Convert.ToBase64String(stream.ToArray())}};
            using(var native=OwnerWindow.ReadPicture(wireImage)){
                Need(native!=null && native.Width==260 && native.Height==260 && native.GetPixel(8,8).G>100);
            }
            using(var w=new OwnerWindow("","0123456789ab1234",true)){
                var flag=System.Reflection.BindingFlags.NonPublic|System.Reflection.BindingFlags.Instance;
                var holder=typeof(OwnerWindow).GetField("stage",flag).GetValue(w) as Panel;
                string stage="";
                w.Progress=t=>stage=t;
                typeof(OwnerWindow).GetMethod("DisplayPicture",flag).Invoke(w,new object[]{wireImage});
                Need(w.Result==null && stage=="扫码就绪" && holder.Controls.Count==1);
                Control local=holder.Controls[0];
                w.Controls.Remove(w.Controls[0]);
                using(var surface=local.Parent.Parent){
                    surface.CreateControl();surface.PerformLayout();
                    holder.PerformLayout();
                    using(var image=new Bitmap(holder.Width,holder.Height)){
                        holder.DrawToBitmap(image,holder.ClientRectangle);
                        var center=image.GetPixel(holder.Width/2,holder.Height/2);
                        Need(center.G>100 && center.R<5 && center.B<5);
                        Console.WriteLine("PASS synthetic PNG on native panel "+holder.Width+"x"+holder.Height);
                    }
                    typeof(OwnerWindow).GetMethod("DropPage",flag).Invoke(w,null);
                    Need(local.IsDisposed && holder.Controls.Count==0);
                }
            }
            wireImage["other"]="private";Need(OwnerWindow.ReadPicture(wireImage)==null);
            wireImage.Remove("other");
            wireImage["png"]="not an image";Need(OwnerWindow.ReadPicture(wireImage)==null);
            wireImage["png"]=Convert.ToBase64String(new byte[352]);Need(OwnerWindow.ReadPicture(wireImage)==null);
        }
        Need(OwnerWindow.Phase("PAGE_LOAD")=="D04");
        Need(OwnerWindow.Phase("WEBVIEW")=="D03");
        Need(OwnerWindow.Phase("NO_MATCH")=="D07");
        Need(OwnerWindow.Phase("UNREACHABLE")=="D08");
        Need(OwnerWindow.Phase("untrusted example")=="D00");
        Need(!OwnerWindow.PageOverdue("WEBVIEW",14999));
        Need(OwnerWindow.PageOverdue("WEBVIEW",15000));
        Need(!OwnerWindow.PageOverdue("PAGE_LOAD",24999));
        Need(OwnerWindow.PageOverdue("PAGE_LOAD",25000));
        Need(!OwnerWindow.PageOverdue(null,205000));
        Need(!OwnerWindow.PageOverdue("finished",205000));
        foreach(var u in new[]{"https://account.xiaomi.com.fake.test/","https://name@account.xiaomi.com/",
            "http://account.xiaomi.com/","https://account.xiaomi.com:8700/","https://account.xiaomi.com\\@foo.example/",
            "https://example.com/","about:blank","file:///account.xiaomi.com","https://account.xiaomi.com//fake",""})
            Need(!OwnerWindow.LoginUrl(u));
        var x=new Map{{"event","verified"},{"target","0123456789ab1234"},{"verified",true},
            {"saved",true},{"installed",true},{"version",8}};
        var joined=new Map(x){{"started",true}};
        Need(OwnerWindow.ResultFor(joined,"",true)==null);
        Need(OwnerWindow.ResultFor(x,"",true,true)==null);
        var ready=OwnerWindow.ResultFor(joined,"",true,true);
        Need(ready!=null && ready.ContainsKey("link") && ((Map)ready["link"])["route"].Equals("direct"));
        Need(!((Map)ready["link"]).ContainsKey("ack"));
        joined["started"]=false;
        Need(OwnerWindow.ResultFor(joined,"",true,true)==null);
        joined["installed"]=false;joined["version"]=null;
        Need(!OwnerWindow.ResultFor(joined,"",true,true).ContainsKey("link"));
        joined["started"]=true;
        Need(OwnerWindow.ResultFor(joined,"",true,true)==null);
        joined["installed"]=true;joined["saved"]=false;joined["save_error"]=true;
        var partial=OwnerWindow.ResultFor(joined,"",true,true);
        Need(partial.ContainsKey("save_error") && !partial.ContainsKey("saved_target"));
        joined["unexpected"]=true;
        Need(OwnerWindow.ResultFor(joined,"",true,true)==null);
        var r=OwnerWindow.ResultFor(x,"",true);
        Need(r!=null && (string)r["saved_target"]=="0123456789ab1234" && r.Count==5);
        Need(OwnerWindow.ResultFor(x,"0123456789ab1235",true)==null);
        Need(OwnerWindow.ResultFor(x,"",false)==null);
        x["saved"]=false;
        Need(!OwnerWindow.ResultFor(x,"",false).ContainsKey("saved_target"));
        x["content"]="must not pass";
        Need(OwnerWindow.ResultFor(x,"",false)==null);
        x.Remove("content");x["version"]="8";
        Need(OwnerWindow.ResultFor(x,"",false)==null);
        var rows=new object[]{new Map{{"choice",new String('a',32)},{"suffix","01AF"}}};
        Need(OwnerWindow.Choices(rows).Count==1);
        Need(OwnerWindow.Choices(new object[]{rows[0],rows[0]})==null);
        Need(OwnerWindow.Choices(new object[]{new Map{{"choice",new String('a',32)},{"suffix","FAKE"}}})==null);
        Need(OwnerWindow.Choices(new object[]{new Map{{"choice",new String('a',32)},{"suffix","01AF"},{"label","private"}}})==null);
        var wire=OwnerWindow.ParseEvent("{\"event\":\"choices\",\"items\":[{\"choice\":\""+new String('d',32)+"\",\"suffix\":\"01AF\"}]}");
        Need(OwnerWindow.Choices(wire["items"]).Count==1);
        SelectionTest(true);SelectionTest(false);
        var reviewed=OwnerWindow.ParseEvent("{\"event\":\"matched\",\"suffix\":\"01AF\"}");
        Need(OwnerWindow.Matched(reviewed)=="01AF");
        Need(OwnerWindow.Matched(wire)==null);
        reviewed["other"]="private";
        Need(OwnerWindow.Matched(reviewed)==null);
        Render(false);Render(true);
        Console.WriteLine("PASS owner origin, item scope, review isolation, wire format and output allowlist");
        return 0;
    }
}
