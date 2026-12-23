// Convert an unmodified alpha PNG to a multi-resolution Windows icon.
// The small DIBs also work in WinForms Icon() and the classic notification area.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Collections.Generic;

public static class OrbitIconWriter {
    static byte[] DIB(Bitmap bitmap) {
        int n=bitmap.Width;
        int stride=((n+31)/32)*4;
        using(var buffer=new MemoryStream())using(var w=new BinaryWriter(buffer)) {
            w.Write(40); w.Write(n); w.Write(n*2);
            w.Write((ushort)1); w.Write((ushort)32);
            w.Write(0); w.Write(n*(n*4+stride)); w.Write(new byte[16]);
            byte[] mask=new byte[stride*n];
            for(int row=0;row<n;row++)for(int x=0;x<n;x++) {
                var c=bitmap.GetPixel(x,n-1-row);
                w.Write(c.ToArgb());
                if(c.A==0)mask[stride*row+x/8]|=(byte)(128>>(x%8));
            }
            w.Write(mask);
            return buffer.ToArray();
        }
    }
    static byte[] PNG(Bitmap bitmap) {
        using(var buffer=new MemoryStream()) {
            bitmap.Save(buffer,ImageFormat.Png);
            return buffer.ToArray();
        }
    }
    static Bitmap Fit(Image src,int size) {
        var dst=new Bitmap(size,size,PixelFormat.Format32bppArgb);
        float ratio=(float)(size-Math.Round(size/32d)*2)/Math.Max(src.Width,src.Height);
        int width=(int)Math.Round(src.Width*ratio),height=(int)Math.Round(src.Height*ratio);
        using(var g=Graphics.FromImage(dst))using(var wrap=new ImageAttributes()) {
            g.CompositingMode=CompositingMode.SourceCopy;
            g.CompositingQuality=CompositingQuality.HighQuality;
            g.InterpolationMode=InterpolationMode.HighQualityBicubic;
            g.PixelOffsetMode=PixelOffsetMode.HighQuality;
            wrap.SetWrapMode(WrapMode.TileFlipXY);
            g.DrawImage(src,new Rectangle((size-width)/2,(size-height)/2,width,height),
                0,0,src.Width,src.Height,GraphicsUnit.Pixel,wrap);
        }
        return dst;
    }
    public static void Write(string folder) {
        var sizes=new[]{16,20,24,28,32,36,40,48,56,60,64,72,96,128,256};
        var images=new List<byte[]>();
        using(var master=Image.FromFile(Path.Combine(folder,"orbit.png"))) {
            if(!Image.IsAlphaPixelFormat(master.PixelFormat))throw new InvalidDataException("Expected alpha PNG.");
            foreach(var n in sizes)using(var fit=Fit(master,n)) {
                if(n==128)File.WriteAllBytes(Path.Combine(folder,"orbit-128.png"),PNG(fit));
                images.Add(n<256?DIB(fit):PNG(fit));
            }
        }
        using(var file=new BinaryWriter(File.Create(Path.Combine(folder,"OrbitDesk.ico")))) {
            file.Write((ushort)0);file.Write((ushort)1);file.Write((ushort)sizes.Length);
            int offset=6+16*sizes.Length;
            for(int i=0;i<sizes.Length;i++) {
                byte edge=(byte)(sizes[i]%256);
                file.Write(edge);file.Write(edge);file.Write((ushort)0);
                file.Write((ushort)1);file.Write((ushort)32);
                file.Write(images[i].Length);file.Write(offset);offset+=images[i].Length;
            }
            foreach(var blob in images)file.Write(blob);
        }
    }
}
