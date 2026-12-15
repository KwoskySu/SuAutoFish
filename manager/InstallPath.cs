// SPDX-License-Identifier: AGPL-3.0-only
using System;
using System.IO;
using System.Text;
using System.Runtime.Versioning;
using System.Runtime.InteropServices;
[assembly:TargetFramework(".NETFramework,Version=v4.8")]

namespace SuAutoFish {
    // Both installers use this one parser. All path operations remain Unicode.
    internal static class InstallPath {
        internal static void Initialize(){
            AppContext.SetSwitch("Switch.System.IO.UseLegacyPathHandling",false);
            AppContext.SetSwitch("Switch.System.IO.BlockLongPaths",false);
        }
        static bool Padding(char c){
            return char.IsWhiteSpace(c)||c=='\uFEFF'||c=='\u200B'||c=='\u200E'||c=='\u200F'
                ||(c>='\u202A'&&c<='\u202E')||(c>='\u2066'&&c<='\u2069');
        }
        static string Unwrap(string s){
            if(string.IsNullOrWhiteSpace(s))throw new IOException("请选择包含 MaaPetit.exe 的文件夹。");
            int start=0,end=s.Length;
            while(start<end&&Padding(s[start]))start++;
            while(end>start&&Padding(s[end-1]))end--;
            if(end-start>=2) {
                char a=s[start],b=s[end-1];
                if((a=='"'&&b=='"')||(a=='\''&&b=='\'')||(a=='“'&&b=='”')||(a=='‘'&&b=='’')){
                    start++;end--;
                    while(start<end&&Padding(s[start]))start++;
                    while(end>start&&Padding(s[end-1]))end--;
                }
            }
            return s.Substring(start,end-start);
        }
        internal static string DirectoryOf(string input) {
            string s=Unwrap(input).Replace('/','\\');
            if(s.StartsWith(@"\\?\",StringComparison.Ordinal))s=s.Substring(4);
            if(s.Length<4 || !(s[0]>='A'&&s[0]<='Z'||s[0]>='a'&&s[0]<='z') ||
                s[1]!=':' || s[2]!='\\' || s.IndexOf(':',2)>=0 || s.IndexOfAny(new[]{'*','?','"','<','>','|','\0','\r','\n'})>=0)
                throw new IOException("请指定本机完整路径，或直接拖入 MaaPetit.exe。");
            if(new DriveInfo(s.Substring(0,1)).DriveType==DriveType.Network)
                throw new IOException("请选择本地磁盘中的 MaaPetit 目录。");
            s=s.TrimEnd('\\');
            if(string.Equals(Path.GetFileName(s),"MaaPetit.exe",StringComparison.OrdinalIgnoreCase))
                s=Path.GetDirectoryName(s);
            if(string.IsNullOrEmpty(s)||s.Length<=3)throw new IOException("请选择具体的 MaaPetit 文件夹。");
            var root=new DirectoryInfo(Path.GetFullPath(s));
            if(root.Parent==null||!root.Exists) throw new IOException("找不到目录，请确认已完整解压并选择正确的文件夹。");
            for(var d=root;d!=null;d=d.Parent)
                if((File.GetAttributes(d.FullName)&FileAttributes.ReparsePoint)!=0)
                    throw new IOException("请选实际目录，不允许符号链接或目录联接。");
            return root.FullName.TrimEnd('\\');
        }
        // Short sibling names leave headroom on deeply nested download paths.
        internal static string Sibling(string file){
            return Path.Combine(Path.GetDirectoryName(file),".suaf-"+Guid.NewGuid().ToString("N"));
        }
        internal static bool Linked(string path) {
            try{return (File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0;}
            catch(FileNotFoundException){return false;}
            catch(DirectoryNotFoundException){return false;}
        }
        public static string FileIn(string root,string name) {
            string p=Path.GetFullPath(Path.Combine(root,name.Replace('/','\\')));
            if(!p.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase))throw new IOException("文件超出安装目录。");
            for(var f=p; f!=null; f=Path.GetDirectoryName(f)){
                if(Linked(f))throw new IOException("组件或目录指向其他位置，请选择实际文件。");
                if(string.Equals(f,root,StringComparison.OrdinalIgnoreCase))break;
            }
            if(Directory.Exists(p))throw new IOException("组件与目录重名。");
            return p;
        }
        // Snapshot only files the installer is about to replace. Never archive account data.
        internal static string SaveBackup(string root,System.Collections.Generic.Dictionary<string,string> states,Func<string,string> hash) {
            if(states.Count==0)throw new IOException("未找到可覆盖的版本。");
            var rel="SuAutoFish-backups/"+DateTime.UtcNow.ToString("yyyyMMdd-HHmmss")+
                "-"+Guid.NewGuid().ToString("N").Substring(0,10);
            var marker=FileIn(root,rel+"/SHA256SUMS.txt");
            var folder=Path.GetDirectoryName(marker);
            if(Directory.Exists(folder))throw new IOException("备份名称冲突。");
            Directory.CreateDirectory(folder);
            var report=new StringBuilder();
            foreach(var kv in states){
                string name=kv.Key.Replace('\\','/');
                string source=FileIn(root,name);
                if(hash(source)!=kv.Value)throw new IOException("等待确认时文件有变动，未覆盖。");
                if(kv.Value==""){
                    report.AppendLine("ABSENT  "+name);
                    continue;
                }
                var dest=FileIn(root,rel+"/"+name+".bak");
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                FileIn(root,rel+"/"+name+".bak");
                File.Copy(source,dest,false);
                if(hash(dest)!=kv.Value||hash(source)!=kv.Value)throw new IOException("旧文件备份未通过校验。");
                report.AppendLine(kv.Value+"  "+name);
            }
            using(var file=new FileStream(FileIn(root,rel+"/SHA256SUMS.txt"),FileMode.CreateNew,FileAccess.Write,FileShare.None))
            using(var w=new StreamWriter(file,new UTF8Encoding(false)))w.Write(report.ToString());
            return folder;
        }
        // Use the Unicode console API directly even when the legacy system code page is not Chinese.
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern IntPtr GetStdHandle(int which);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true,ExactSpelling=true)]
        static extern bool ReadConsoleW(IntPtr handle,[Out] char[] buffer,uint length,out uint read,IntPtr control);
        internal static string ReadLine(){
            if(Console.IsInputRedirected)return null;
            var handle=GetStdHandle(-10);
            var data=new char[1024];
            var line=new StringBuilder();
            while(line.Length<32768) {
                uint count;
                if(!ReadConsoleW(handle,data,(uint)data.Length,out count,IntPtr.Zero)||count==0)return null;
                line.Append(data,0,(int)count);
                if(data[count-1]=='\n')return line.ToString().TrimEnd('\r','\n');
            }
            throw new IOException("路径过长。");
        }

    }
}
