using System;
using System.IO;
using System.Text;
using System.Collections.Generic;

static class TestUploadPipe{
    public static int Main(){
        var records=new List<string>();
        string input="file path and noise\nORBIT_UPLOAD 0 2016 extra\n ORBIT_UPLOAD 0 2016\n"+
          "ORBIT_UPLOAD 64 2016\nORBIT_UPLOAD 00 2016\nORBIT_UPLOAD 0 0\nORBIT_UPLOAD 0 2201\n"+
          "ORBIT_UPLOAD 0 2016\r\nORBIT_UPLOAD 0 2016\nORBIT_UPLOAD 64 2016\n"+
          "ORBIT_UPLOAD 32 2016\nORBIT_UPLOAD 128 2020\nORBIT_UPLOAD 2x 2016\n"+
          "ORBIT_UPLOAD 3000 2016\nORBIT_UPLOAD -1 2016\nORBIT_UPLOAD 064 2016\n"+
          "ORBIT_UPLOAD 100 2016 trailing\nORBIT_UPLOAD 128 2016\n"+
          "ORBIT_UPLOAD 2016 2016\nORBIT_UPLOAD 2016 2016\n"+
          "ORBIT_UPLOAD 0 2016\ntraceback\n";
        UploadPipe.Drain(new StringReader(input),(sent,total)=>records.Add(sent+"/"+total)).GetAwaiter().GetResult();
        if(String.Join(",",records)!="0/2016,64/2016,128/2016,2016/2016")return 1;
        var reader=new StringReader(input);
        int n=0;
        UploadPipe.Drain(reader,(sent,total)=>{n++;throw new InvalidOperationException();}).GetAwaiter().GetResult();
        if(reader.ReadLine()!=null || n!=1)return 2;
        var normal=new StringBuilder();
        for(int i=0;i<2020;i+=64)normal.AppendLine("ORBIT_UPLOAD "+i+" 2020");
        normal.AppendLine("ORBIT_UPLOAD 2020 2020");
        int count=0;
        UploadPipe.Drain(new StringReader(normal.ToString()),(sent,total)=>count++).GetAwaiter().GetResult();
        if(count!=33)return 3;
        Console.WriteLine("PASS metered worker pipe, ordered counts, bad input, callback loss, EOF");
        return 0;
    }
}
