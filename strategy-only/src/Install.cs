// SPDX-License-Identifier: AGPL-3.0-only
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
[assembly: AssemblyTitle("SuAutoFish Strategy")]
[assembly: AssemblyVersion("0.1.4.0")]
[assembly: AssemblyFileVersion("0.1.4.0")]
namespace SuAutoFish {
    internal static class ConsoleInstaller {
        static bool Interactive {get{return Environment.UserInteractive&&!Console.IsInputRedirected&&!Console.IsOutputRedirected;}}
        static bool ApproveStop(string action,string exe,int[] ids){
            if(!Interactive)return false;
            Console.WriteLine("\n{0}前需强制停止本目录内的 MaaPetit。\n{1}\nPID {2}",action,exe,String.Join(", ",ids));
            Console.WriteLine("当前任务会中断，未保存的进度可能丢失。");
            Console.Write("确认请输入 STOP 并回车，其他输入或直接回车取消：");
            return InstallPath.ReadLine()=="STOP";
        }
        static bool ApproveOverwrite(string root){
            if(!Interactive)return false;
            Console.WriteLine("将备份并覆盖 "+root+" 中的鱼塘组件。其他插件的修改可能被替换。");
            foreach(var item in Engine.ProfileFor(root).Parts){
                string current=Engine.Hash(Engine.FileAt(root,item.Name));
                if(current!=""&&!item.Allowed(current))Console.WriteLine("  检测到冲突  "+item.Name);
            }
            Console.WriteLine("原文件将保存在 SuAutoFish-backups。停止运行中的客户端需另行确认。");
            Console.Write("输入 OVERWRITE 确认覆盖，其他输入取消：");
            return InstallPath.ReadLine()=="OVERWRITE";
        }
        static int Check(string root, Report report){
            if(report.State==Mode.Clean){Console.WriteLine("未安装");return 10;}
            foreach(var name in new[]{"v014","v013","v012"}){
                Catalog.Selected=name;
                if(Engine.Inspect(root).State==Mode.Installed){
                    Console.WriteLine("已安装 0.1."+name[3]);
                    return 0;
                }
            }
            if(report.State==Mode.Upgrade){
                Console.WriteLine("发现早期版本或安装未完成，请选择更新或还原。");
                return 11;
            }
            Console.WriteLine(report.Detail);return 12;
        }
        static int Execute(string op,string raw) {
            string folder=InstallPath.DirectoryOf(raw);
            Catalog.Selected=op.EndsWith("-012")?"v012":op.EndsWith("-013")?"v013":"v014";
            var report=Engine.Inspect(folder);
            if(op=="--status")return Check(folder,report);
            bool install=op!="--uninstall",overwrite=op.StartsWith("--overwrite",StringComparison.Ordinal);
            if(!report.CanOverwrite||report.State==Mode.Repair&&!overwrite)throw new IOException(report.Detail);
            if(!overwrite&&(install&&report.State==Mode.Installed||!install&&report.State==Mode.Clean)){
                Console.WriteLine(install?"已安装所选版本":"已是原版");return 0;
            }
            string action=overwrite?"覆盖安装":!install?"卸载":report.State==Mode.Upgrade?"切换或更新":"安装";
            string snapshot=Engine.ValidateInputs(folder,overwrite);
            Engine.CheckRecovery(folder);
            if(overwrite&&!ApproveOverwrite(folder))throw new OperationCanceledException();
            if(Engine.ValidateInputs(folder,overwrite)!=snapshot)throw new IOException("等待期间文件有变动，请重新检测。");
            Host.RequireExit(folder,action,ApproveStop,()=>Engine.ValidateInputs(folder,overwrite)==snapshot);
            var end=Engine.Apply(folder,install,(n,m)=>{if(n==100||n==48)Console.WriteLine(m);},overwrite?snapshot:null,false);
            if(end.State!=(install?Mode.Installed:Mode.Clean))throw new IOException("验证失败");
            if(install)Console.WriteLine("0.1."+Catalog.Selected[3]+" 已验证。启动 MaaPetit，选择「鱼塘自动钓鱼 → 抛竿策略 → 甩狙」。");
            else Console.WriteLine("已恢复本版本原程序和配置入口。");
            if(overwrite)Console.WriteLine("原文件已留在安装目录的 SuAutoFish-backups。");
            return 0;
        }
        public static int Main(string[] args){
            InstallPath.Initialize();
            bool dropped=args.Length==1&&!args[0].StartsWith("--",StringComparison.Ordinal);
            bool interactive=(dropped||args.Length==0)&&Interactive;
            try{
                Console.OutputEncoding=Console.IsOutputRedirected?new UTF8Encoding(false):Encoding.Unicode;
                Console.WriteLine("SuAutoFish 0.1.4 · 纯策略 · Windows x64\nhttps://github.com/KwoskySu/SuAutoFish");
                string[] choices={"","--install","--uninstall","--status","--overwrite","--install-013","--overwrite-013","--install-012","--overwrite-012"};
                string op,raw;
                if(interactive){
                    Console.WriteLine("1 安装 0.1.4    2 卸载    3 检查    4 覆盖 0.1.4");
                    Console.WriteLine("5 安装 0.1.3    6 覆盖 0.1.3    7 安装 0.1.2    8 覆盖 0.1.2");
                    Console.WriteLine("纯策略版保留官方桌面与自动更新。暂停更新请用完整安装器。");
                    int selected;
                    if(!Int32.TryParse(InstallPath.ReadLine(),out selected)||selected<1||selected>=choices.Length)return 4;
                    op=choices[selected];
                    if(dropped)raw=args[0];else{
                        Console.WriteLine("输入 MaaPetit 目录或拖入 MaaPetit.exe，回车使用本工具所在目录。");
                        raw=InstallPath.ReadLine();
                        if(raw==null)return 4;
                        if(String.IsNullOrWhiteSpace(raw))raw=AppDomain.CurrentDomain.BaseDirectory;
                    }
                    Console.WriteLine("目标目录  "+InstallPath.DirectoryOf(raw));
                }else{
                    if(args.Length!=2||!choices.Skip(1).Contains(args[0])){
                        Console.WriteLine("用法：SuAutoFish-Strategy-0.1.4.exe "+String.Join("|",choices.Skip(1))+" <目录>");return 7;
                    }
                    op=args[0];raw=args[1];
                }
                return Execute(op,raw);
            }catch(OperationCanceledException){Console.WriteLine("操作已取消。");return 4;}
            catch(UnauthorizedAccessException){Console.WriteLine("请检查安装目录权限或以管理员身份重试。");return 5;}
            catch(Exception e){Console.WriteLine("未完成。"+e.Message);return 3;}
            finally{if(interactive){Console.WriteLine("按回车关闭。");InstallPath.ReadLine();}}
        }
    }
}
