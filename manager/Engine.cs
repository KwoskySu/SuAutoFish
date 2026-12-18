using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

namespace SuAutoFish {
  internal sealed class Part {
    public readonly string Name,Clean,Installed;
    readonly string[] earlier;
    public bool Allowed(string hash) {
      return hash==Clean||hash==Installed||(hash!=""&&earlier.Contains(hash));
    }
    public Part(string name,string clean,string installed,params string[] old) {
      Name=name;Clean=clean;Installed=installed;earlier=old;
    }
  }
  internal enum Mode { NotFound, Unsupported, Clean, Upgrade, Installed, Repair }
  internal sealed class Report {
    public Mode State;
    public string Root, Detail;
    public int Different;
    public bool Paused;
    public bool CanOverwrite { get {return CanInstall||CanRemove||State==Mode.Repair;} }
    public bool CanInstall { get { return State==Mode.Clean || State==Mode.Upgrade; } }
    public bool CanRemove { get { return State==Mode.Installed || State==Mode.Upgrade; } }
    public Report(Mode mode, string path, string detail, int n=0) {
      State=mode; Root=path; Detail=detail; Different=n;
    }
  }
  internal static class Engine {
    public const string Exe="MaaPetit.exe", Config="config/mxu-MaaPetit.json";
    internal static readonly Encoding Utf8=new UTF8Encoding(false,true);
    public static readonly string Local=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SuAutoFish");
    internal static string Digest(Stream f) {
      using(var h=SHA256.Create()) return BitConverter.ToString(h.ComputeHash(f)).Replace("-","");
    }
    internal static string Digest(byte[] data) {
      using(var f=new MemoryStream(data,false))return Digest(f);
    }
    internal static string Hash(string path) {
      if(!File.Exists(path))return "";
      using(var file=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read,131072,FileOptions.SequentialScan))return Digest(file);
    }
    static bool Reparse(string p) {
      try {return (File.GetAttributes(p)&FileAttributes.ReparsePoint)!=0;}
      catch(FileNotFoundException){return false;}
      catch(DirectoryNotFoundException){return false;}
    }
    public static string RootOf(string path){return InstallPath.DirectoryOf(path);}
    public static string FileAt(string root,string name){return InstallPath.FileIn(root,name);}
    public static Dictionary<string,object> Parse(string content) {
      var json=new JavaScriptSerializer {MaxJsonLength=32*1024*1024,RecursionLimit=128};
      return json.Deserialize<Dictionary<string,object>>(content);
    }
    static bool Val(Dictionary<string,object> obj,string k,string expect) {
      object v;
      return obj!=null&&obj.TryGetValue(k,out v)&&String.Equals(v as string,expect,StringComparison.Ordinal);
    }
    static string ReadHostVersion(string root) {
      try{
        var desc=Parse(File.ReadAllText(FileAt(root,"interface.json"),Utf8));
        if(!Val(desc,"name","MaaPetit"))return null;
        object v;
        return desc!=null&&desc.TryGetValue("version",out v)?v as string:null;
      }catch{return null;}
    }
    internal static Profile ProfileFor(string root){
      var candidates=Catalog.Profiles.Where(p=>p.Flavor==Catalog.Selected).ToArray();
      var host=ReadHostVersion(root);
      if(String.IsNullOrEmpty(host))return null;
      return candidates.FirstOrDefault(p=>String.Equals(host,p.Host,StringComparison.Ordinal));
    }
    const string PauseName="plugins/SuAutoFish/auto-update.paused";
    static readonly byte[] PauseBytes=Utf8.GetBytes("SuAutoFish.pause/1\n");
    static bool PauseState(string root) {
      return Hash(FileAt(root,PauseName))!="";
    }
    static bool IsLegacy(string path,string hash) {
      if(String.IsNullOrEmpty(hash)||!File.Exists(path))return false;
      if(Catalog.Legacy.ContainsKey(hash))return true;
      try{
        if(new FileInfo(path).Length>16777216)return false;
        var bytes=File.ReadAllBytes(path);
        var normalized=Utf8.GetBytes(Utf8.GetString(bytes).TrimStart('\uFEFF').Replace("\r\n","\n"));
        return Catalog.Legacy.ContainsKey(Digest(normalized));
      }catch{return false;}
    }
    public static Report Inspect(string root) {
      try {
        root=RootOf(root);
        string exe=FileAt(root,Exe),spec=FileAt(root,"interface.json");
        if(!File.Exists(exe)||!File.Exists(spec))return new Report(Mode.NotFound,root,"请选择含 MaaPetit.exe 和 interface.json 的完整目录。");
        var profile=ProfileFor(root);
        if(profile==null){
          var ver=ReadHostVersion(root);
          return new Report(Mode.Unsupported,root,String.IsNullOrEmpty(ver)?"仅支持 MaaPetit 0.2.6-beta.8 版本安装插件，未检测到合法的 0.2.6-beta.8 版本，不允许进行安装（不提供全量安装）。":"仅支持 MaaPetit 0.2.6-beta.8 版本安装插件，当前版本（"+ver+"）不允许进行安装（不提供全量安装）。");
        }
        string other=Catalog.Pure?"plugins/SuAutoFish/manifest.json":"plugins/SuAutoFishStrategy/manifest.json";
        if(Hash(FileAt(root,other))!="")return new Report(Mode.Unsupported,root,"请先用另一版安装器卸载，再切换安装形式。");
        bool paused=!Catalog.Pure&&PauseState(root);
        bool clean=!paused,installed=true,repair=false;
        int changes=0;
        foreach(var f in profile.Parts) {
          string p=FileAt(root,f.Name),hash=Hash(p);
          if(f.Clean!=""&&f.Clean==f.Installed) {
            if(IsLegacy(p,hash)) {
              clean=false;installed=false;changes++;
            }else if(hash!=f.Clean){
              clean=false;installed=false;repair=true;changes++;
            }
            continue;
          }
          clean&=hash==f.Clean; installed&=hash==f.Installed;
          if(!f.Allowed(hash))repair=true;
          if(hash!=f.Installed)changes++;
        }
        if(installed)return new Report(Mode.Installed,root,paused?"插件已安装，MaaPetit 自动更新已暂停。":"插件已安装，打开 MaaPetit 即可从「自动流」下方进入。"){Paused=paused};
        if(clean)return new Report(Mode.Clean,root,"已找到 MaaPetit "+profile.Host+"，可以安装。",changes);
        if(repair)return new Report(Mode.Repair,root,"检测到部分组件已被修改或缺失，建议使用「覆盖安装」并自动备份。",changes){Paused=paused};
        return new Report(Mode.Upgrade,root,"已检测到 MaaPetit "+profile.Host+" 的旧版插件或部分组件，可一键更新或还原。",changes){Paused=paused};
      } catch(PathTooLongException){return new Report(Mode.Unsupported,root,"此目录路径过长，请缩短上级文件夹名称。");}
      catch(UnauthorizedAccessException){return new Report(Mode.Unsupported,root,"无法读取程序目录，请检查文件权限。");}
      catch(IOException ex){return new Report(Mode.Unsupported,root,ex.Message);}
      catch(Exception){return new Report(Mode.Unsupported,root,"无法解析 MaaPetit 版本信息，请检查程序是否完整。");}
    }
    public static string Locate() {
      var candidates=new List<string>();
      try{var last=Path.Combine(Local,"last-path.txt");if(File.Exists(last))candidates.Add(File.ReadAllText(last));}catch{}
      candidates.Add(AppDomain.CurrentDomain.BaseDirectory);
      foreach(var p in Process.GetProcessesByName("MaaPetit")){
        try{candidates.Add(Path.GetDirectoryName(Host.Image(p)));}catch{}finally{p.Dispose();}
      }
      foreach(var d in DriveInfo.GetDrives().Where(d=>d.DriveType==DriveType.Fixed)){
        candidates.Add(Path.Combine(d.Name,"XBGDMAA"));candidates.Add(Path.Combine(d.Name,"MaaPetit"));
      }
      foreach(var p in candidates){
        try{if(!String.IsNullOrWhiteSpace(p)&&File.Exists(Path.Combine(p,Exe))&&File.Exists(Path.Combine(p,"interface.json")))return RootOf(p);}catch{}
      }
      return "";
    }
    public static void Remember(string root) {
      try{Directory.CreateDirectory(Local);File.WriteAllText(Path.Combine(Local,"last-path.txt"),root,Utf8);}catch{}
    }
    public static Stream Resource(string name) {
      var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
      if(stream==null)throw new InvalidDataException("内置资源不完整。");
      return stream;
    }
    static void Idle(string root) {
      if(Host.Matching(root).Count>0)throw new InvalidOperationException("MaaPetit 正在运行。请正常退出后重试。");
    }
    public static void StartClient(string root,bool dedicated) {
      Idle(root);
      var result=Inspect(root);
      if(result.State!=Mode.Installed && result.State!=Mode.Clean)throw new InvalidOperationException(result.Detail);
      var exe=FileAt(result.Root,Exe);
      var info=new ProcessStartInfo(exe,dedicated && result.State==Mode.Installed?"--suautofish":""){
        WorkingDirectory=result.Root,UseShellExecute=true,WindowStyle=ProcessWindowStyle.Normal
      };
      using(var p=Process.Start(info)){}
    }
    // Never serialize the user's entire configuration: touch only the enum in
    // this exact option. All other bytes, including unknown extensions, survive.
    static readonly Regex Strategy=new Regex(
      @"(?<!\\)""InlandLakeFishing_CastStrategy""\s*:\s*\{[^{}]*?""caseName""\s*:\s*""(?<value>pond_flick_plus|flick_cast)""(?=[^{}]*\})",
      RegexOptions.CultureInvariant,TimeSpan.FromSeconds(2));
    static string HintPath(string root) {
      return Path.Combine(Local,"selection-"+Digest(Utf8.GetBytes(root.ToUpperInvariant())).Substring(0,24)+".txt");
    }
    static string SnapshotOption(string root,string input,bool install,out string hint) {
      hint=null;
      var all=Strategy.Matches(input);
      var list=new HashSet<int>();
      if(install){
        string note=HintPath(root);
        if(!File.Exists(note))return input;
        string[] parts;
        try{parts=File.ReadAllLines(note,Utf8);}catch{return input;}
        if(parts.Length!=2||parts[0]!=Digest(Utf8.GetBytes(input)))return input;
        foreach(var item in parts[1].Split(',')){
          int i;
          if(!Int32.TryParse(item,out i)||i<0||i>=all.Count||all[i].Groups["value"].Value!="flick_cast")return input;
          list.Add(i);
        }
      }else{
        for(int i=0;i<all.Count;i++)if(all[i].Groups["value"].Value=="pond_flick_plus")list.Add(i);
      }
      if(list.Count==0)return input;
      var text=new StringBuilder(input);
      foreach(int index in list.OrderByDescending(v=>v)){
        var g=all[index].Groups["value"];
        text.Remove(g.Index,g.Length);text.Insert(g.Index,install?"pond_flick_plus":"flick_cast");
      }
      string changed=text.ToString();
      if(!install)hint=Digest(Utf8.GetBytes(changed))+"\n"+String.Join(",",list.OrderBy(n=>n));
      return changed;
    }
    static void ValidateConfig(string raw){
      try{
        var config=Parse(raw.TrimStart('\uFEFF'));
        if(config==null || !config.ContainsKey("instances"))throw new FormatException();
      }catch{throw new IOException("自动流配置无法安全读取，已取消，原文件保持不变。");}
    }
    sealed class Change {
      public string Path,Before,After,Backup,Temp,Member;
      public byte[] Content;
      public bool Done;
    }
    static void EnsureParent(string root,string file,List<string> made){
      var d=new DirectoryInfo(Path.GetDirectoryName(file));
      var stack=new Stack<string>();
      while(d!=null&&!d.Exists){
        if(!d.FullName.StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase))throw new IOException("不安全的写入路径。");
        stack.Push(d.FullName);d=d.Parent;
      }
      foreach(var dir in stack){Directory.CreateDirectory(dir);made.Add(dir);}
    }
    static void PurgeEmpty(string dir){
      try{if(Directory.Exists(dir)&&!Reparse(dir)&&!Directory.EnumerateFileSystemEntries(dir).Any())Directory.Delete(dir,false);}catch{}
    }
    static void CleanupFile(string file,string expected){
      if(file==null||String.IsNullOrEmpty(expected))return;
      try{if(!Reparse(file)&&File.Exists(file)&&Hash(file)==expected)File.Delete(file);}catch{}
    }

    public static string ValidateInputs(string root,bool overwrite=false) {
      using(var data=Resource("payload.zip")){
        if(Digest(data)!=Catalog.PackageHash)throw new IOException("内置资源损坏。操作未执行。");
      }
      var cfg=Catalog.Pure?null:FileAt(root,Config);
      if(cfg!=null&&File.Exists(cfg))ValidateConfig(File.ReadAllText(cfg,Utf8));
      var profile=ProfileFor(root);
      if(profile==null)throw new IOException("仅支持 MaaPetit 0.2.6-beta.8 版本安装插件，非该版本不允许操作（不提供全量安装）。");
      var hashes=profile.Parts.Select(x=>Hash(FileAt(root,x.Name))).ToArray();
      return (!Catalog.Pure&&PauseState(root)).ToString()+":"+Hash(FileAt(root,"interface.json"))+":"+(cfg==null?"":Hash(cfg))+":"+String.Join(":",hashes);
    }
    // Older releases edited two already-present source files. A verified input can be
    // reverted by copying unchanged ranges from that file; the installer ships no source.
    static byte[] Original(string root,Profile profile,Part part) {
      string path=FileAt(root,part.Name);
      if(File.Exists(path)){
        if(new FileInfo(path).Length>16777216)throw new IOException("组件大小异常。");
        var current=File.ReadAllBytes(path);
        if(Digest(current)==part.Clean)return current;
        byte[] normalized=current;
        try{ normalized=Utf8.GetBytes(Utf8.GetString(current).TrimStart('\uFEFF').Replace("\r\n","\n")); }
        catch(DecoderFallbackException){}
        foreach(var bytes in new[]{current,normalized}){
          var sum=Digest(bytes);
          if(sum==part.Clean)return bytes;
          int[] spans;
          if(Catalog.Legacy.TryGetValue(sum,out spans)){
            using(var original=new MemoryStream()){
              for(int k=0;k<spans.Length;k+=2)original.Write(bytes,spans[k],spans[k+1]);
              var result=original.ToArray();
              if(Digest(result)==part.Clean)return result;
            }
          }
        }
      }
      var zipName="MaaPetit-v"+profile.Host+"-win-x86_64.zip";
      foreach(var folder in new[]{AppDomain.CurrentDomain.BaseDirectory,root}){
        var zipPath=FileAt(Path.GetFullPath(folder).TrimEnd('\\'),zipName);
        if(!File.Exists(zipPath))continue;
        using(var data=new FileStream(zipPath,FileMode.Open,FileAccess.Read,FileShare.Read)){
          if(data.Length>500*1024*1024 || Digest(data)!=profile.Archive)continue;
          data.Position=0;
          using(var zip=new ZipArchive(data,ZipArchiveMode.Read)){
            var member=zip.GetEntry(part.Name);
            if(member==null||member.Length>1024*1024)continue;
            using(var input=member.Open())
            using(var buffer=new MemoryStream()){
              input.CopyTo(buffer);
              var bytes=buffer.ToArray();
              if(Digest(bytes)==part.Clean)return bytes;
            }
          }
        }
      }
      throw new IOException("原版 "+Path.GetFileName(part.Name)+" 缺失或内容不符。请把官方 "+zipName+" 放在本工具或 MaaPetit 目录，再执行覆盖。");
    }
    public static void CheckRecovery(string root){
      var p=ProfileFor(root);
      if(p==null)throw new IOException("仅支持 MaaPetit 0.2.6-beta.8 版本安装插件，非该版本不允许操作（不提供全量安装）。");
      foreach(var part in p.Parts){
        if(part.Clean!=""&&part.Clean==part.Installed&&part.Name.EndsWith(".py")){
          string path=FileAt(root,part.Name);
          if(IsLegacy(path,Hash(path)))Original(root,p,part);
        }
      }
    }
    public static Report Apply(string requested,bool install,Action<int,string> setProgress,string approved=null,bool? pause=null) {
      string root=RootOf(requested);
      var mutexId="Local\\SuAutoFish-"+Digest(Utf8.GetBytes(root.ToUpperInvariant())).Substring(0,24);
      using(var mutex=new Mutex(false,mutexId)){
        try{if(!mutex.WaitOne(0))throw new IOException("另一份管理器正在更新，请等待完成。");}catch(AbandonedMutexException){}
        try{return ApplyInner(root,install,setProgress,approved,pause);}finally{mutex.ReleaseMutex();}
      }
    }
    static Report ApplyInner(string root,bool install,Action<int,string> progress,string approved,bool? pause) {
      bool overwrite=install&&approved!=null;
      progress(4,"校验版本和文件…");
      Report report=Inspect(root);
      if(report.State==Mode.Unsupported||report.State==Mode.NotFound)throw new IOException(report.Detail);
      if(report.State==Mode.Repair&&!overwrite)throw new IOException(report.Detail);
      bool wanted=!Catalog.Pure&&install&&(pause??report.Paused);
      bool policyOnly=install&&!overwrite&&report.State==Mode.Installed;
      if((policyOnly&&wanted==report.Paused)||(!install&&report.State==Mode.Clean))return report;
      if(overwrite&&ValidateInputs(root,true)!=approved)throw new IOException("等待期间文件发生变化，请重新确认覆盖。");
      Idle(root);
      var work=new List<Change>();
      var dirs=new List<string>();
      string hint=null;
      var profile=ProfileFor(root);
      if(profile==null)throw new IOException("仅支持 MaaPetit 0.2.6-beta.8 版本安装插件，非该版本不允许操作（不提供全量安装）。");
      var parts=install?profile.Parts.AsEnumerable():profile.Parts.Reverse();
      foreach(var part in parts) {
        var path=FileAt(root,part.Name);
        string before=Hash(path),after=install?part.Installed:part.Clean;
        if(part.Clean!=""&&part.Clean==part.Installed&&!IsLegacy(path,before))continue;
        if(before!=after||overwrite&&part.Clean!=part.Installed){
          var item=new Change{Path=path,Before=before,After=after,Member=(install?"current/":"original/")+part.Name};
          if(part.Name.EndsWith(".py")&&part.Clean!=""&&after==part.Clean)item.Content=Original(root,profile,part);
          work.Add(item);
        }
      }
      if(wanted!=report.Paused)work.Add(new Change{Path=FileAt(root,PauseName),
        Before=Hash(FileAt(root,PauseName)),After=wanted?Digest(PauseBytes):"",
        Content=wanted?PauseBytes:null});
      string cfg=Catalog.Pure?null:FileAt(root,Config);
      string cfgDigest=cfg==null?"":Hash(cfg);
      if(cfgDigest!=""&&!policyOnly){
        byte[] raw=File.ReadAllBytes(cfg);
        if(Digest(raw)!=cfgDigest)throw new IOException("配置正在写入，请稍后重试。");
        string text=Utf8.GetString(raw);
        ValidateConfig(text);
        string changed=SnapshotOption(root,text,install,out hint);
        if(changed!=text){
          ValidateConfig(changed);
          var bytes=Utf8.GetBytes(changed);
          work.Add(new Change{Path=cfg,Before=cfgDigest,After=Digest(bytes),Content=bytes});
        }
      }
      bool success=false;
      string backup=null;
      if(overwrite){
        Idle(root);
        var states=work.Where(i=>i.Member!=null).ToDictionary(i=>i.Path.Substring(root.Length+1),i=>i.Before);
        backup=InstallPath.SaveBackup(root,states,Hash);
        if(ValidateInputs(root,true)!=approved)throw new IOException("备份期间文件发生变化，请重新确认。");
      }
      try {
        using(var data=Resource("payload.zip")){
          if(Digest(data)!=Catalog.PackageHash)throw new IOException("插件数据完整性校验失败。");
          data.Position=0;
          using(var zip=new ZipArchive(data,ZipArchiveMode.Read,true)){
            foreach(var item in work){
              EnsureParent(root,item.Path,dirs);
              FileAt(root,item.Path.Substring(root.Length+1));
              string token=InstallPath.Sibling(item.Path);
              item.Backup=token+".old";
              item.Temp=token+".new";
              if(item.After=="")continue;
              using(var output=new FileStream(item.Temp,FileMode.CreateNew,FileAccess.Write,FileShare.None,131072,FileOptions.SequentialScan)){
                if(item.Content!=null)output.Write(item.Content,0,item.Content.Length);
                else{
                  var member=zip.GetEntry(profile.Prefix+item.Member);
                  if(member==null&&item.Member.StartsWith("current/"))
                    member=zip.GetEntry(profile.Prefix+profile.Flavor+"/"+item.Member.Substring(8));
                  if(member==null||member.Length>120*1024*1024)throw new InvalidDataException("组件已损坏。");
                  using(var input=member.Open())input.CopyTo(output);
                }
                output.Flush(true);
              }
              if(Hash(item.Temp)!=item.After)throw new IOException("暂存文件校验失败。");
            }
          }
        }
        progress(48,"资源校验通过，正在切换组件…");
        Idle(root);
        if(cfg!=null&&cfgDigest!=Hash(cfg))throw new IOException("配置正在变化，已取消本次操作。");
        int n=0;
        foreach(var item in work){
          Idle(root);
          FileAt(root,item.Path.Substring(root.Length+1));
          if(item.Before!=Hash(item.Path)||Reparse(item.Temp)||Reparse(item.Backup))throw new IOException("目标文件已变化。");
          if(item.After=="")File.Move(item.Path,item.Backup);
          else if(item.Before=="")File.Move(item.Temp,item.Path);
          else File.Replace(item.Temp,item.Path,item.Backup);
          item.Done=true;
          if(Hash(item.Path)!=item.After||Hash(item.Backup)!=item.Before)throw new IOException("组件写入未通过校验。");
          progress(49+(++n)*40/work.Count,install?"正在安装 SuAutoFish…":"正在还原 MaaPetit…");
        }
        var result=Inspect(root);
        if(result.Paused!=wanted||result.State!=(install?Mode.Installed:Mode.Clean))throw new IOException("应用校验失败。");
        if(hint!=null){
          // Keep only a digest and selected choice indexes, not the profile,
          // credentials, catch history, filenames or UID.
          try{
            Directory.CreateDirectory(Local);
            File.WriteAllText(HintPath(root),hint,Utf8);
          }catch{}
        }
        if(install&&!policyOnly&&!Catalog.Pure)try{if(File.Exists(HintPath(root))&&!Reparse(HintPath(root)))File.Delete(HintPath(root));}catch{}
        if(backup!=null)result.Detail="已覆盖，备份保存在 SuAutoFish-backups 目录。";
        success=true;
        progress(100,install?"安装完成，已校验全部组件。":"已还原原版，历史渔获保留。");
        return result;
      } finally {
        if(!success){
          bool rollbackOk=true;
          foreach(var item in work.AsEnumerable().Reverse().Where(j=>j.Done)){
            try{
              if(Hash(item.Path)!=item.After||Hash(item.Backup)!=item.Before){rollbackOk=false;continue;}
              if(item.Before=="")File.Delete(item.Path);
              else if(item.After=="")File.Move(item.Backup,item.Path);
              else File.Replace(item.Backup,item.Path,null);
              rollbackOk&=Hash(item.Path)==item.Before;
            }catch{rollbackOk=false;}
          }
          if(!rollbackOk)throw new IOException("检测到并发改动。请保留 .old 文件并检查程序目录。");
        }
        foreach(var item in work){
          CleanupFile(item.Temp,item.After);
          if(success)CleanupFile(item.Backup,item.Before);
        }
        if(!success)foreach(var p in dirs.AsEnumerable().Reverse())PurgeEmpty(p);
        if(success&&!Catalog.Pure){
            PurgeEmpty(Path.Combine(root,@"plugins\SuAutoFish\WebGPU\D3D12"));
            PurgeEmpty(Path.Combine(root,@"plugins\SuAutoFish\WebGPU"));
        }
        if(success&&!install){
          PurgeEmpty(Path.Combine(root,Catalog.Pure?@"plugins\SuAutoFishStrategy":@"plugins\SuAutoFish"));
          PurgeEmpty(Path.Combine(root,"plugins"));
        }
      }
    }
  }
}
