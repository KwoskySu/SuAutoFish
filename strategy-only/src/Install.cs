// SPDX-License-Identifier: AGPL-3.0-only
// SuAutoFish 0.1.3 strategy-only installer. No network, account or display dependency.
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

[assembly: AssemblyTitle("SuAutoFish Strategy")]
[assembly: AssemblyVersion("0.1.3.0")]
[assembly: AssemblyFileVersion("0.1.3.0")]
namespace SuAutoFish {
    internal static class Program {
        const string Prefix = @"python\Lib\site-packages\maapetit\agent\";
        const string AgentMain = "main.py";
        const string Lake = @"action\inland_lake_fishing.py";
        const string Import = "import maapetit.agent.action.inland_lake_fishing\n";
        const string Extra = Import+"import maapetit.agent.action.pond_flick_plus\n";
        const string Entry = "        runtime = Runtime(context)\n        adapter = runtime._foreground_input()\n        params = parse_custom_param(argv.custom_action_param)\n        result = run_inland_lake_fishing(\n";
        // Dispatch inside the existing task guard. Do not nest two task sessions.
        const string Hook = "        # SuAutoFish 0.1.3 - pond flick only (modified 2026-12-15)\n"
            +"        params = parse_custom_param(argv.custom_action_param)\n"
            +"        if params.get(\"cast_strategy\") == \"flick_cast\":\n"
            +"            from maapetit.agent.action import pond_flick_plus as _su\n"
            +"            _rt = _su.Runtime(context)\n"
            +"            return bool(_su.run_inland_lake_fishing(\n"
            +"                _rt, _rt._foreground_input(), dict(params, pond_boost=True, pond_gpu_optimized=True), context=context,\n"
            +"                maa_task_id=getattr(getattr(argv, \"task_detail\", None), \"task_id\", None),\n"
            +"            ).succeeded)\n"
            +"        runtime = Runtime(context)\n"
            +"        adapter = runtime._foreground_input()\n"
            +"        result = run_inland_lake_fishing(\n";
        static readonly UTF8Encoding UTF8 = new UTF8Encoding(false,true);
        static string Hash(byte[] bytes) {
            using(var alg=SHA256.Create()) return BitConverter.ToString(alg.ComputeHash(bytes)).Replace("-","");
        }
        static string FileHash(string p) {
            if(!File.Exists(p))return "";
            using(var f=File.OpenRead(p))
            using(var alg=SHA256.Create()) return BitConverter.ToString(alg.ComputeHash(f)).Replace("-","");
        }
        static byte[] Resource(string key) {
            using(var s=Assembly.GetExecutingAssembly().GetManifestResourceStream(key))
            using(var m=new MemoryStream()) {
                if(s==null)throw new InvalidDataException("内置策略文件缺失。");
                s.CopyTo(m);return m.ToArray();
            }
        }
        static void CheckRegular(string path){
            if(InstallPath.Linked(path))throw new IOException("检测到目录链接，已中止。");
        }
        static string SafePath(string root,string file){return InstallPath.FileIn(root,file);}
        static string Root(string raw){return InstallPath.DirectoryOf(raw);}
        sealed class Change {
            public string Name, File, Before, After, Temp, Undo;
            public byte[] Data;
            public bool Done;
        }
        static bool VerifyHost(string root) {
            var json=new JavaScriptSerializer { MaxJsonLength=8*1024*1024 };
            var host=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(SafePath(root,"interface.json"),UTF8));
            bool newer=host["version"] as string=="0.2.6-beta.7";
            if(host["name"] as string!="MaaPetit" || (!newer&&host["version"] as string!="0.2.6-beta.6"))
                throw new IOException("仅支持 MaaPetit 0.2.6-beta.6 或 beta.7 Windows x64。");
            foreach(var dep in (newer?Catalog.Dependencies7:Catalog.Dependencies))if(FileHash(SafePath(root,dep.Key))!=dep.Value)
                throw new IOException("此版本或组件与发行包不兼容，已取消。遇到 "+Path.GetFileName(dep.Key));
            return newer;
        }
        static List<Change> Plan(string root,bool install,bool overwrite,out bool clean,out bool full,bool legacy=false) {
            bool newer=VerifyHost(root);
            var originals=newer?Catalog.Stock7:Catalog.Stock;
            var changes=new List<Change>(); clean=full=true;
            foreach(var name in Catalog.Modules.Keys.Concat(new[]{Lake,AgentMain})){
                var file=SafePath(root,Prefix+name);
                if(!Directory.Exists(Path.GetDirectoryName(file)))throw new IOException("缺少 Agent 组件目录，请完整解压官方便携包。");
                var before=FileHash(file);
                if(before!=""&&new FileInfo(file).Length>16*1024*1024)throw new IOException("组件大小异常，请检查原版安装。");
                byte[] data;
                bool pristine,installed,known,alternate;
                if(name==AgentMain||name==Lake){
                    var old=Resource((newer?"stock7.":"stock.")+Path.GetFileName(name));
                    if(Hash(old)!=originals[name])throw new IOException("内置原版校验失败。");
                    string code=UTF8.GetString(old),orig=name==AgentMain?Import:Entry,mod=name==AgentMain?Extra:Hook;
                    int k=code.IndexOf(orig,StringComparison.Ordinal);
                    if(k<0||k!=code.LastIndexOf(orig,StringComparison.Ordinal))throw new IOException("找不到唯一接入位置。");
                    string previous=mod.Replace("SuAutoFish 0.1.3","SuAutoFish 0.1.2").Replace(", pond_gpu_optimized=True","");
                    var modified=UTF8.GetBytes(code.Replace(orig,legacy?previous:mod));
                    pristine=before==originals[name];
                    installed=before==Hash(modified);
                    alternate=before==Hash(UTF8.GetBytes(code.Replace(orig,legacy?mod:previous)));
                    data=install?modified:old;
                }else{
                    data=Resource((legacy?"v012.":"")+Path.GetFileName(name));
                    string desired=(legacy?Catalog.Legacy:Catalog.Modules)[name];
                    if(Hash(data)!=desired)throw new IOException("内置策略校验失败。");
                    pristine=before=="";
                    installed=before==desired;
                    alternate=before==(legacy?Catalog.Modules:Catalog.Legacy)[name];
                    if(!install)data=null;
                }
                known=pristine||installed||alternate||(!newer&&before==Catalog.Previous[name]);
                if(!known&&!overwrite)throw new IOException("已保护 "+Path.GetFileName(name)+"。仅在确认其他修改可以替换后，选择 4 备份并覆盖。");
                clean&=pristine;full&=installed;
                var after=data==null?"":Hash(data);
                if(overwrite||after!=before)changes.Add(new Change{Name=Prefix+name,File=file,Before=before,After=after,Data=data});
            }
            if(!install)changes.Reverse();
            return changes;
        }
        static bool ApproveOverwrite(string root,List<Change> changes){
            if(!Environment.UserInteractive||Console.IsInputRedirected||Console.IsOutputRedirected)return false;
            Console.WriteLine("覆盖安装到 "+root+"\n将先把以下原有文件备份到 SuAutoFish-backups，再重新写入。其他补丁的修改可能被替换。");
            foreach(var item in changes)Console.WriteLine("  "+item.Name+(item.Before==""?" （新增）":""));
            Console.Write("确认覆盖请输入 OVERWRITE，其他输入取消。若需停止 MaaPetit 将另行询问。");
            return InstallPath.ReadLine()=="OVERWRITE";
        }
        static bool Prompt(string op,string exe,int[] ids) {
            if(!Environment.UserInteractive || Console.IsInputRedirected || Console.IsOutputRedirected)return false;
            Console.WriteLine("\n{0}需要强制停止下列 MaaPetit 进程。",op);
            Console.WriteLine("{0}\nPID {1}",exe,String.Join(", ",ids));
            Console.WriteLine("自动任务和常驻辅助会立即停止，未保存的进度可能丢失。");
            Console.Write("确认同意请输入 STOP 并回车，其他输入或直接回车取消：");
            return String.Equals(InstallPath.ReadLine(),"STOP",StringComparison.Ordinal);
        }
        static void Idle(string root) {
            if(Host.Matching(root).Count!=0)throw new IOException("客户端已重新启动，请重新执行。");
        }
        static void Apply(string root,bool install,List<Change> changes,bool overwrite,bool legacy) {
            if(overwrite&&!ApproveOverwrite(root,changes))throw new OperationCanceledException();
            var manifest=FileHash(SafePath(root,"interface.json"));
            Host.RequireExit(root,overwrite?"覆盖安装":install?"安装":"卸载",Prompt,()=>{
                bool wasClean,wasFull;
                var fresh=Plan(root,install,overwrite,out wasClean,out wasFull,legacy);
                return manifest==FileHash(SafePath(root,"interface.json")) &&
                    fresh.Count==changes.Count && fresh.All(f=>changes.Any(c=>
                        f.Name==c.Name && f.Before==c.Before && f.After==c.After));
            });
            Idle(root);
            VerifyHost(root);
            if(overwrite){
                var backup=InstallPath.SaveBackup(root,changes.ToDictionary(c=>c.Name,c=>c.Before),FileHash);
                Console.WriteLine("备份已核验  "+backup);
            }
            bool finished=false;
            ConsoleCancelEventHandler wait=(s,e)=>e.Cancel=true;
            Console.CancelKeyPress+=wait;
            try{
                foreach(var item in changes){
                    var token=InstallPath.Sibling(item.File);
                    item.Temp=token+".tmp";item.Undo=token+".old";
                    if(item.Data==null)continue;
                    using(var output=new FileStream(item.Temp,FileMode.CreateNew,FileAccess.Write,FileShare.None)){
                        output.Write(item.Data,0,item.Data.Length);output.Flush(true);
                    }
                    if(FileHash(item.Temp)!=item.After)throw new IOException("写入前校验失败。");
                }
                foreach(var item in changes){
                    Idle(root);
                    if(FileHash(SafePath(root,item.Name))!=item.Before)throw new IOException("文件正在变化。");
                    CheckRegular(item.Temp);CheckRegular(item.Undo);
                    if(item.Data==null)File.Move(item.File,item.Undo);
                    else if(item.Before=="")File.Move(item.Temp,item.File);
                    else File.Replace(item.Temp,item.File,item.Undo);
                    item.Done=true;
                    if(FileHash(item.File)!=item.After||FileHash(item.Undo)!=item.Before)throw new IOException("替换后校验失败。");
                }
                Idle(root);
                bool clean,full;
                if(Plan(root,install,false,out clean,out full,legacy).Count!=0||!(install?full:clean))throw new IOException("结果校验失败。");
                finished=true;
            }finally{
                bool restored=true;
                if(!finished){
                    foreach(var item in changes.AsEnumerable().Reverse().Where(i=>i.Done)) {
                        try{
                            if(FileHash(item.File)!=item.After||FileHash(item.Undo)!=item.Before){restored=false;continue;}
                            if(item.Before=="")File.Delete(item.File);
                            else if(item.After=="")File.Move(item.Undo,item.File);
                            else File.Replace(item.Undo,item.File,null);
                            restored&=FileHash(item.File)==item.Before;
                        }catch{restored=false;}
                    }
                }
                foreach(var c in changes){
                    if(!String.IsNullOrEmpty(c.Temp)&&File.Exists(c.Temp)&&FileHash(c.Temp)==c.After)File.Delete(c.Temp);
                    if(finished&&File.Exists(c.Undo)&&FileHash(c.Undo)==c.Before)File.Delete(c.Undo);
                }
                Console.CancelKeyPress-=wait;
                if(!restored)throw new IOException("出现并发改动，请保留 .old 文件并核对目录。");
            }
        }
        public static int Main(string[] args){
            InstallPath.Initialize();
            bool dropped=args.Length==1&&!args[0].StartsWith("--");
            bool interactive=(args.Length==0||dropped)&&!Console.IsInputRedirected&&!Console.IsOutputRedirected;
            try{
                if(Console.IsOutputRedirected)Console.OutputEncoding=new UTF8Encoding(false);else Console.OutputEncoding=Encoding.Unicode;
                Console.WriteLine("SuAutoFish 0.1.3 · 纯策略安装包 · Windows x64");
                Console.WriteLine("https://github.com/KwoskySu/SuAutoFish");
                string action, raw;
                if(interactive) {
                    Console.WriteLine("1 安装 0.1.3   2 卸载   3 检查   4 覆盖 0.1.3");
                    Console.WriteLine("5 安装 0.1.2   6 覆盖 0.1.2   回车退出");
                    Console.WriteLine("纯策略包保留官方桌面和自动更新。需要暂停自动更新请使用完整界面版。");
                    string a=InstallPath.ReadLine();
                    action=a=="1"?"--install":a=="2"?"--uninstall":a=="3"?"--status":a=="4"?"--overwrite":a=="5"?"--install-012":a=="6"?"--overwrite-012":"";
                    if(action=="")return 4;
                    string current=AppDomain.CurrentDomain.BaseDirectory;
                    if(dropped)raw=args[0];
                    else{
                        Console.WriteLine("输入 MaaPetit 目录或拖入 MaaPetit.exe，直接回车使用本工具所在目录。");
                        raw=InstallPath.ReadLine();
                        if(raw==null)return 4;
                        if(String.IsNullOrWhiteSpace(raw))raw=current;
                    }
                    Console.WriteLine("目标目录  "+Root(raw));
                }else{
                    if(args.Length!=2||!(new[]{"--install","--uninstall","--status","--overwrite","--install-012","--overwrite-012"}).Contains(args[0])){
                        Console.WriteLine("用法：SuAutoFish-Strategy-0.1.3.exe --install|--uninstall|--status|--overwrite|--install-012|--overwrite-012 <MaaPetit目录>");return 7;
                    }
                    action=args[0];raw=args[1];
                }
                string root=Root(raw);
                using(var gate=new Mutex(false,"Local\\SuAutoFish-"+Hash(UTF8.GetBytes(root.ToUpperInvariant())).Substring(0,24))){
                    try{if(!gate.WaitOne(0))throw new IOException("另一份安装工具正在工作。");}catch(AbandonedMutexException){}
                    try{
                        bool clean,full;
                        bool legacy=action=="--install-012"||action=="--overwrite-012";
                        bool overwrite=action=="--overwrite"||action=="--overwrite-012";
                        bool install=action=="--install"||action=="--install-012"||overwrite;
                        var plan=Plan(root,install,overwrite,out clean,out full,legacy);
                        if(action=="--status"){
                            bool oldClean,oldFull;
                            Plan(root,false,false,out oldClean,out oldFull,true);
                            Console.WriteLine(full?"已安装 0.1.3":clean?"未安装":oldFull?"已安装 0.1.2，可更新":"可更新或修复");
                            return full?0:clean?10:11;
                        }
                        if(plan.Count!=0)Apply(root,install,plan,overwrite,legacy);
                        Console.WriteLine(!install?"已还原原版策略。":legacy?
                            "0.1.2 已验证。选择鱼塘自动钓鱼的甩狙。":
                            "0.1.3 已验证。选择鱼塘自动钓鱼的甩狙。启用原版 DirectML 后自动使用同帧优化。");
                        return 0;
                    }finally{gate.ReleaseMutex();}
                }
            }catch(OperationCanceledException){Console.WriteLine("操作已取消。");return 4;}
            catch(UnauthorizedAccessException){Console.WriteLine("权限不足，请正常退出 MaaPetit 后重试，或以管理员身份运行本工具。");return 5;}
            catch(Exception ex){Console.WriteLine("未完成。"+ex.Message);return 3;}
            finally{if(interactive){Console.WriteLine("按回车关闭。");InstallPath.ReadLine();}}
        }
    }
}
