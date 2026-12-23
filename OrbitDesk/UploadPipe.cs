using System;
using System.IO;
using System.Threading.Tasks;
using System.Text.RegularExpressions;

// The worker's stdout contains just the final result. Never forward stderr to
// the view. Accept only the two counters for this one install operation.
static class UploadPipe {
    static readonly Regex Pattern=new Regex(@"\AORBIT_UPLOAD (0|[1-9][0-9]{0,3}) ([1-9][0-9]{0,3})\z",
        RegexOptions.CultureInvariant);
    internal static async Task Drain(TextReader stream,Action<int,int> show){
        int last=-1,total=0;
        string line;
        while((line=await stream.ReadLineAsync().ConfigureAwait(false))!=null){
            if(show==null || line.Length>24)continue;
            Match m=Pattern.Match(line);
            if(!m.Success)continue;
            int n=int.Parse(m.Groups[1].Value,System.Globalization.CultureInfo.InvariantCulture);
            int limit=int.Parse(m.Groups[2].Value,System.Globalization.CultureInfo.InvariantCulture);
            if(limit>2200 || n>limit || n<=last || (last<0?n!=0:total!=limit))continue;
            last=n;total=limit;
            try{show(n,total);}catch{show=null;}
        }
    }
}
