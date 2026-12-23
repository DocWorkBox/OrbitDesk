using System;
using System.IO;
using System.Text.RegularExpressions;

// A redirected or unavailable known folder may be returned as an empty
// string. Path.Combine("",...) would then write under the working directory.
// Use the same validated, existing local profile as the worker process.
static class OrbitFolders {
    public static bool Valid(string path){
        if(String.IsNullOrWhiteSpace(path) || !Regex.IsMatch(path,@"\A[A-Za-z]:\\")
            || path.Length<=3 || path.IndexOf(':',2)>=0 || path.IndexOf('/')>=0)return false;
        string clean=path.TrimEnd('\\');
        foreach(var name in clean.Substring(Math.Min(clean.Length,3)).Split('\\'))
            if(name.Length==0 || name.EndsWith(".") || name.EndsWith(" ")
                    || name.IndexOfAny(Path.GetInvalidFileNameChars())>=0)return false;
        try{return String.Equals(Path.GetFullPath(clean),clean,StringComparison.OrdinalIgnoreCase);}
        catch{return false;}
    }
    public static string Local(){
        string path=Environment.GetEnvironmentVariable("LOCALAPPDATA");
        if(!Valid(path) || !Directory.Exists(path))throw new IOException("LOCAL_STORAGE");
        return path.TrimEnd('\\');
    }
    public static bool Ready(){
        try{Local();return true;}catch{return false;}
    }
    public static string User(string name){
        if(String.IsNullOrEmpty(name) || name=="." || name==".." || name.IndexOfAny(Path.GetInvalidFileNameChars())>=0)
            throw new ArgumentException();
        return Path.Combine(Local(),"OrbitDesk",name);
    }
    public static void PrepareRender(){
        string tmp=Path.GetTempPath();
        if(!Valid(tmp) || !Directory.Exists(tmp))throw new IOException("TEST_PATH");
        string root=Path.Combine(tmp,"OrbitDesk-render-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        // Only this test process and its children. No real profile, grants or settings.
        foreach(string key in new[]{"LOCALAPPDATA","APPDATA","USERPROFILE","HOME"})
            Environment.SetEnvironmentVariable(key,root);
        Environment.SetEnvironmentVariable("WEBVIEW2_USER_DATA_FOLDER",User("Interface"));
    }
}
