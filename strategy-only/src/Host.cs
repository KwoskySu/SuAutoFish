using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace SuAutoFish {
  // Shared by the standalone manager and the independent, console-only installer.
  // There is no PID/command input or stored consent. Only the verified install
  // directory's MaaPetit.exe is eligible, never a game, service or child tree.
  internal static class Host {
    const uint QueryPath=0x1000, EndProcess=0x0001, Wait=0x00100000;
    const uint Signaled=0, Timeout=258;
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool QueryFullProcessImageName(SafeProcessHandle process, int flags, StringBuilder name, ref int len);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern SafeProcessHandle OpenProcess(uint access,bool inherit,int id);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern uint WaitForSingleObject(SafeProcessHandle process,uint ms);
    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool TerminateProcess(SafeProcessHandle process,uint exitCode);

    static string PathFor(SafeProcessHandle process){
      int n=32768;
      var text=new StringBuilder(n);
      if (!QueryFullProcessImageName(process,0,text,ref n)) return null;
      return Path.GetFullPath(text.ToString());
    }
    public static string Image(Process p){
      if (!p.ProcessName.Equals("MaaPetit",StringComparison.OrdinalIgnoreCase))return null;
      using (var h=OpenProcess(QueryPath,false,p.Id))return h.IsInvalid ? null : PathFor(h);
    }
    static string Target(string folder){
      return Path.Combine(Path.GetFullPath(folder),"MaaPetit.exe");
    }
    public static List<int> Matching(string folder){
      var result=new List<int>();
      var exe=Target(folder);
      foreach(var process in Process.GetProcessesByName("MaaPetit")){
        using(process){
          try {
            var path=Image(process);
            if(path==null){
              if(!process.HasExited)throw new UnauthorizedAccessException("无法核对 MaaPetit 的程序路径。");
            }else if(String.Equals(path,exe,StringComparison.OrdinalIgnoreCase))result.Add(process.Id);
          }catch(InvalidOperationException){if(!process.HasExited)throw;}
        }
      }
      result.Sort();
      return result;
    }

    sealed class Bound : IDisposable {
      internal readonly int Id;
      internal readonly SafeProcessHandle Handle;
      internal Bound(int id,string exe){
        Id=id;
        // Hold the same handle across the dialog so a recycled PID can
        // never redirect a previously approved operation to a new process.
        Handle=OpenProcess(QueryPath|Wait|EndProcess,false,id);
        if(Handle.IsInvalid){
          int err=Marshal.GetLastWin32Error();
          Handle.Dispose();
          if(err==5)throw new UnauthorizedAccessException("需要管理员权限才能处理该目录的 MaaPetit。");
          throw new IOException("MaaPetit 已退出或状态发生变化，请重新检测。");
        }
        if(!String.Equals(PathFor(Handle),exe,StringComparison.OrdinalIgnoreCase)){
          Handle.Dispose();
          throw new IOException("进程路径不匹配，已取消。");
        }
      }
      internal bool Alive(){
        uint status=WaitForSingleObject(Handle,0);
        if(status==Signaled)return false;
        if(status==Timeout)return true;
        throw new Win32Exception(Marshal.GetLastWin32Error());
      }
      internal void Stop(){
        if(!Alive())return;
        if(!TerminateProcess(Handle,1)){
          int err=Marshal.GetLastWin32Error();
          if(Alive())throw new Win32Exception(err);
        }
        if(WaitForSingleObject(Handle,10000)!=Signaled)throw new IOException("未能确认 MaaPetit 已退出。文件未替换。");
      }
      public void Dispose(){Handle.Dispose();}
    }

    internal static void RequireExit(string root,string operation,Func<string,string,int[],bool> confirm,Func<bool> unchanged){
      string exe=Target(root);
      var targets=new List<Bound>();
      try{
        foreach(int id in Matching(root))targets.Add(new Bound(id,exe));
        int[] prior=targets.Where(t=>t.Alive()).Select(t=>t.Id).ToArray();
        if(prior.Length==0)return;
        if(!Environment.UserInteractive || confirm==null || !confirm(operation,exe,(int[])prior.Clone()))
          throw new OperationCanceledException("未同意强制停止，操作已取消。");
        if(!unchanged() || !Matching(root).SequenceEqual(prior) ||
          !targets.Where(t=>t.Alive()).Select(t=>t.Id).SequenceEqual(prior))
          throw new IOException("等待确认时客户端或文件已变化。请重新操作并确认。");
        foreach(var t in targets)if(prior.Contains(t.Id))t.Stop();
        if(Matching(root).Count>0)throw new IOException("检测到新的 MaaPetit 实例，操作已中止。");
      }finally{
        foreach(var t in targets)t.Dispose();
      }
    }
  }
}
