using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Principal;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Markup;
using System.Windows.Shapes;
using System.Windows.Threading;
using Microsoft.Win32;
using IOPath=System.IO.Path;
using Brush=System.Windows.Media.Brush;
using Button=System.Windows.Controls.Button;
using TextBox=System.Windows.Controls.TextBox;
using Application=System.Windows.Application;
using MessageBox=System.Windows.MessageBox;

[assembly: AssemblyTitle("SuAutoFish 插件管理器")]
[assembly: AssemblyDescription("MaaPetit 鱼塘钓鱼二次修改版 · 离线安装与还原工具")]
[assembly: AssemblyProduct("SuAutoFish 0.1.7")]
[assembly: AssemblyVersion("0.1.7.0")]
[assembly: AssemblyFileVersion("0.1.7.0")]
[assembly: AssemblyInformationalVersion("0.1.7-Praxidike")]
[assembly: AssemblyCompany("SuAutoFish")]

namespace SuAutoFish {
  public sealed class Manager {
    public readonly Window Window;
    readonly TextBox path;
    readonly Canvas tide;
    readonly DispatcherTimer tick,debounce;
    readonly List<Ellipse> dots=new List<Ellipse>();
    readonly ImageSource night,day;
    bool bright,busy,rendering;
    double phase;
    int epoch;
    Report report;
    T Node<T>(string name) where T:FrameworkElement {return (T)Window.FindName(name);}
    Button Btn(string n){return Node<Button>(n);}
    TextBlock Text(string n){return Node<TextBlock>(n);}
    static Color Ink(string s){return (Color)ColorConverter.ConvertFromString(s);}
    static Brush Paint(string s){var b=new SolidColorBrush(Ink(s));b.Freeze();return b;}
    static ImageSource ImageFile(string name) {
      var b=new BitmapImage();
      using(var stream=Engine.Resource(name)){
        b.BeginInit();b.CacheOption=BitmapCacheOption.OnLoad;b.StreamSource=stream;b.EndInit();
        b.Freeze();return b;
      }
    }
    static ImageBrush Art(ImageSource source) {
      return new ImageBrush(source){Stretch=Stretch.UniformToFill,AlignmentX=AlignmentX.Right,AlignmentY=AlignmentY.Center};
    }
    static Brush Gradient(string a,string b,double angle=0) {
      return new LinearGradientBrush(Ink(a),Ink(b),angle);
    }
    public Manager(string initial,bool preview=false){
      rendering=preview;
      Window=(Window)Application.LoadComponent(new Uri("/SuAutoFish-0.1.7;component/Manager.xaml",UriKind.Relative));
      var avatar=ImageFile("avatar.png");
      Node<Border>("Avatar").Background=Art(avatar);Window.Icon=avatar;
      night=ImageFile("stars.png");day=ImageFile("meadow.png");
      path=Node<TextBox>("Target");
      path.Text=initial;
      tide=Node<Canvas>("Tide");
      for(int i=0;i<160;i++){
        double r=i%37==0?3.5:1.8;
        var star=new Ellipse{Width=r,Height=r,Opacity=.53};
        dots.Add(star);tide.Children.Add(star);
      }
      ApplyTheme(false);
      tick=new DispatcherTimer(DispatcherPriority.Background){Interval=TimeSpan.FromMilliseconds(74)};
      tick.Tick+=(s,e)=>{if(Window.WindowState!=WindowState.Minimized&&Window.IsActive&&SystemParameters.ClientAreaAnimation){phase+=.052;Wave();}};
      debounce=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(480)};
      debounce.Tick+=(s,e)=>{debounce.Stop();Refresh();};
      Window.Loaded+=(s,e)=>{if(!preview){Refresh();tick.Start();}};
      Window.Closing+=(s,e)=>{if(busy)e.Cancel=true;};
      Window.Closed+=(s,e)=>{tick.Stop();debounce.Stop();};
      Btn("Mini").Click+=(s,e)=>Window.WindowState=WindowState.Minimized;
      Btn("Close").Click+=(s,e)=>Window.Close();
      Btn("Theme").Click+=(s,e)=>ApplyTheme(!bright);
      Btn("Strategy").Click+=(s,e)=>{
        const string openSource="https://github.com/KwoskySu/SuAutoFish";
        try{Process.Start(new ProcessStartInfo(openSource){UseShellExecute=true});}
        catch{Text("Hint").Text=openSource;}
      };
      Btn("Source").Click+=(s,e)=>{
        try{Process.Start(new ProcessStartInfo("https://github.com/architect9331/MaaPetit"){UseShellExecute=true});}
        catch{Text("Hint").Text="https://github.com/architect9331/MaaPetit";}
      };
      Node<Grid>("Header").MouseLeftButtonDown+=(s,e)=>{
        if(e.LeftButton==MouseButtonState.Pressed&&!(e.OriginalSource is Button))Window.DragMove();
      };
      Btn("Pick").Click+=(s,e)=>{
        using(var picker=new System.Windows.Forms.FolderBrowserDialog()){
          picker.Description="选择包含 MaaPetit.exe 的安装目录";
          picker.ShowNewFolderButton=false;
          if(Directory.Exists(path.Text))picker.SelectedPath=path.Text;
          if(picker.ShowDialog()==System.Windows.Forms.DialogResult.OK){path.Text=picker.SelectedPath;Refresh();}
        }
      };
      Window.AllowDrop=true;
      Window.PreviewDragOver+=(s,e)=>{e.Effects=!busy&&e.Data.GetDataPresent(DataFormats.FileDrop)?DragDropEffects.Copy:DragDropEffects.None;e.Handled=true;};
      Window.PreviewDrop+=(s,e)=>{
        if(busy||!e.Data.GetDataPresent(DataFormats.FileDrop))return;
        var files=(string[])e.Data.GetData(DataFormats.FileDrop);
        if(files.Length!=1)return;
        path.Text=files[0];e.Handled=true;Refresh();
      };
      path.TextChanged+=(s,e)=>{
        if(rendering||busy)return;
        epoch++;
        SetActions(null);
        debounce.Stop();debounce.Start();
      };
      path.KeyDown+=(s,e)=>{if(e.Key==Key.Return){e.Handled=true;Refresh();}};
      Btn("Refresh").Click+=(s,e)=>Refresh();
      Node<CheckBox>("PauseUpdates").Click+=(s,e)=>SetActions(report);
      Btn("Install").Click+=(s,e)=>Apply(true);
      Btn("Remove").Click+=(s,e)=>Apply(false);
      Btn("Overwrite").Click+=(s,e)=>Apply(true,true);
      Btn("Launch").Click+=(s,e)=>{
        try{if(report!=null)Engine.StartClient(report.Root,report.State==Mode.Installed);}
        catch(Exception ex){ShowError(ex);}
      };
      SetActions(null);
    }
    void Wave() {
      for(int i=0;i<dots.Count;i++){
        double d=i%40/39.0,j=i/40.0,k=Math.Floor(j);
        double y=32+9*k+11*Math.Sin(d*6.2+phase-k*.29)+7*Math.Cos(d*11.7-phase*.54+k*.31);
        Canvas.SetLeft(dots[i],234+d*332);Canvas.SetTop(dots[i],y);
        dots[i].Opacity=Math.Max(.05,Math.Sin(d*Math.PI)*(.45-.06*k));
      }
    }
    public void ApplyTheme(bool isDay) {
      bright=isDay;
      string[] keys={"Text","Sub","Soft","Main","OnMain","Edge","Surface","Hover","Field","Green","Danger"};
      string[] colors=isDay?
        new[]{"#193345","#405F70","#617785","#1F4A61","#FFFFFF","#4D6095A7","#C8FFFDF7","#4576ABC9","#80FDFBF3","#21816E","#A24634"}:
        new[]{"#FFF8E9","#C7D5EE","#ABC0DD","#F4C759","#161F3D","#4CA8CEF5","#991A2B51","#3E8FBCFF","#70101D3B","#85E4CF","#FFBCA6"};
      for(int i=0;i<keys.Length;i++)Window.Resources[keys[i]]=Paint(colors[i]);
      Node<Border>("Frame").Background=isDay?Gradient("#FFF4D8","#E3F3F3",34):Gradient("#171F3D","#0C1832",40);
      Node<Border>("Hero").Background=isDay?Gradient("#FFF3BF","#A8E3EF"):Gradient("#253666","#0A193B");
      Node<Border>("Poster").Background=Art(isDay?day:night);
      Btn("Theme").Content=isDay?"\uE708":"\uE706";
      foreach(var dot in dots)dot.Fill=Paint(dot.Width>3?(isDay?"#BF790C":"#FFDD75"):(isDay?"#247BA0":"#A2D8FF"));
      Wave();
    }
    void SetActions(Report state) {
      Btn("Overwrite").IsEnabled=!busy&&state!=null&&state.CanOverwrite;
      var pause=Node<CheckBox>("PauseUpdates");
      pause.IsEnabled=!busy&&state!=null&&state.CanOverwrite;
      bool settingsOnly=state!=null&&state.State==Mode.Installed&&state.Paused!=(pause.IsChecked==true);
      Btn("Install").IsEnabled=!busy&&state!=null&&(state.CanInstall||settingsOnly);
      Btn("Remove").IsEnabled=!busy&&state!=null&&state.CanRemove;
      Btn("Launch").IsEnabled=!busy&&state!=null&&(state.State==Mode.Installed||state.State==Mode.Clean);
      Btn("Install").Content=settingsOnly?"应用设置":state!=null&&state.State==Mode.Upgrade?"一键更新":state!=null&&state.State==Mode.Installed?"已安装":"一键安装";
      Btn("Launch").Content=state!=null&&state.State==Mode.Installed?"打开 SuAutoFish  ↗":"打开 MaaPetit  ↗";
    }
    void SetState(Report r) {
      report=r;
      Node<CheckBox>("PauseUpdates").IsChecked=r.Paused;
      string label=r.State==Mode.Installed?"已安装":r.State==Mode.Clean?"可以安装":r.State==Mode.Upgrade?"有可用更新":
        r.State==Mode.NotFound?"尚未选择":r.State==Mode.Repair?"待修复":"暂不可用";
      Text("State").Text=label;
      Node<Ellipse>("Dot").SetResourceReference(Shape.FillProperty,r.State==Mode.Unsupported||r.State==Mode.Repair?"Danger":r.State==Mode.Installed?"Green":"Main");
      Text("Hint").Text=r.Detail;Text("Hint").ToolTip=r.Detail;
      Text("ActionNote").Text=r.State==Mode.Installed?"卸载后恢复原版，优化鱼塘任务切回甩狙。":"替换桌面程序及鱼塘组件，卸载可还原。";
      Text("ActionSub").Text="若 MaaPetit 正在运行，须先同意强制停止。";
      if(r.State==Mode.Repair)Text("ActionNote").Text="覆盖前备份冲突文件，保留原有账本。";
      SetActions(r);
    }
    void SetBusy(bool held){
      busy=held;
      path.IsReadOnly=held;
      Btn("Close").IsEnabled=Btn("Pick").IsEnabled=Btn("Refresh").IsEnabled=!held;
      Node<ProgressBar>("Progress").Visibility=held?Visibility.Visible:Visibility.Hidden;
      SetActions(report);
    }
    void ReportProgress(int n,string text){
      Node<ProgressBar>("Progress").Value=n;
      Text("Hint").Text=text;
    }
    public void PreviewState(string dir) {SetState(Engine.Inspect(dir));}
    async void Refresh(){
      debounce.Stop();
      if(busy)return;
      int current=++epoch;
      string chosen=path.Text;
      SetActions(null);
      Text("State").Text="正在检测";
      Text("Hint").Text="核对客户端和鱼塘组件…";
      if(String.IsNullOrWhiteSpace(chosen)){
        SetState(new Report(Mode.NotFound,"","选择安装目录或拖入 MaaPetit.exe，即可检测。"));return;
      }
      var result=await Task.Run(()=>Engine.Inspect(chosen));
      if(current!=epoch)return;
      SetState(result);
      if(result.CanOverwrite){
        rendering=true;path.Text=result.Root;rendering=false;
      }
    }
    void ShowError(Exception ex) {
      MessageBox.Show(Window,ex.Message,"SuAutoFish · 操作未完成",MessageBoxButton.OK,MessageBoxImage.Warning);
    }
    async void Apply(bool install,bool overwrite=false){
      if(busy||report==null)return;
      debounce.Stop();epoch++;
      string folder=report.Root;
      bool requested=install&&Node<CheckBox>("PauseUpdates").IsChecked==true;
      bool settingOnly=install&&!overwrite&&report.State==Mode.Installed;
      if(install&&!settingOnly&&!WarningDialogs.ConfirmAll(Window)){
        Text("State").Text="已取消";
        Text("Hint").Text="未完成安装前警示确认，操作已取消。";
        return;
      }
      SetBusy(true);Text("State").Text=overwrite?"等待覆盖确认":install?"正在安装":"正在卸载";
      try {
        var result=await Task.Run(()=>{
          try{
            return Program.Manage(folder,install,overwrite,requested,Window,(n,s)=>Window.Dispatcher.Invoke(()=>ReportProgress(n,s)),install&&!settingOnly);
          }catch(UnauthorizedAccessException){
            if(new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator))throw;
            Window.Dispatcher.Invoke(()=>ReportProgress(14,"需要 Windows 授权。强制停止将另行确认。"));
            var op=overwrite?"--overwrite":install?"--install":"--uninstall";
            if(install)op+=requested?" --pause-updates":" --resume-updates";
            if(install&&!settingOnly)op+=" --warnings-accepted";
            var start=new ProcessStartInfo(Assembly.GetExecutingAssembly().Location,op+" --target \""+folder+"\""){
              UseShellExecute=true,Verb="runas"
            };
            using(var child=Process.Start(start)){
              child.WaitForExit();
              if(child.ExitCode==4)throw new OperationCanceledException();
              if(child.ExitCode!=0)throw new IOException("操作未完成，请确认 MaaPetit 已退出并检查目录权限。");
            }
            return Engine.Inspect(folder);
          }
        });
        if(result.State!=(install?Mode.Installed:Mode.Clean))throw new IOException("请重新检测文件状态。");
        SetState(result);Engine.Remember(folder);
        Text("Hint").Text=settingOnly?(result.Paused?"自动更新已暂停，仍可手动更新。":"已恢复 MaaPetit 原有更新策略。"):overwrite?"覆盖完成，旧文件保存在安装目录的 SuAutoFish-backups 文件夹。":install?"安装完成。点击右下角打开 SuAutoFish。":"已还原原版客户端和鱼塘文件，渔获账本保留。";
      }catch(OperationCanceledException){
        Text("State").Text="已取消";Text("Hint").Text="已取消本次操作。";
      }catch(System.ComponentModel.Win32Exception ex) when(ex.NativeErrorCode==1223){
        Text("State").Text="已取消";Text("Hint").Text="Windows 授权已取消，操作未执行。";
      }catch(Exception ex){ShowError(ex);Text("State").Text="未完成";Text("Hint").Text="未能完成操作，请重新检测。";}
      finally{SetBusy(false);}
    }
  }

  internal static class Program {
    static bool ConfirmReplace(Window owner,string root) {
      if(!Environment.UserInteractive)return false;
      if(owner!=null&&!owner.Dispatcher.CheckAccess())return owner.Dispatcher.Invoke(()=>ConfirmReplace(owner,root));
      var prof=Engine.ProfileFor(root);
      if(prof==null)throw new IOException("仅支持 MaaPetit 0.2.6-beta.8 版本安装插件，非该版本不允许操作（不提供全量安装）。");
      var conflicts=prof.Parts.Where(x=>!x.Allowed(Engine.Hash(Engine.FileAt(root,x.Name))))
        .Select(x=>x.Name).ToArray();
      string summary=conflicts.Length==0?"将重新写入 SuAutoFish 桌面程序和鱼塘组件。":
          "同时还原以下冲突文件（其他插件对此处的修改将被替换）\n"+String.Join("\n",conflicts);
      string warning="覆盖安装 SuAutoFish 0.1.7\n"+root+"\n\n"+summary+
        "\n\n写入前，原文件会备份到安装目录中的 SuAutoFish-backups。自动流和历史渔获将保留。"+
        "\n如需停止正在运行的 MaaPetit，将另行请求确认。\n\n确认覆盖安装？";
      return (owner==null?MessageBox.Show(warning,"SuAutoFish · 覆盖安装",MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No):
          MessageBox.Show(owner,warning,"SuAutoFish · 覆盖安装",MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No))==MessageBoxResult.Yes;
    }
    static bool ConfirmPause(Window owner,string root) {
      if(!Environment.UserInteractive)return false;
      if(owner!=null&&!owner.Dispatcher.CheckAccess())return owner.Dispatcher.Invoke(()=>ConfirmPause(owner,root));
      const string title="SuAutoFish · 更新风险确认";
      string note="确认暂停此目录的 MaaPetit 自动更新？\n"+root+"\n\n将不再自动检查和安装更新，可能错过安全补丁、问题修复和游戏版本适配，部分功能可能失效。请定期手动检查更新。\n\n仅影响此目录。取消勾选并应用设置，或卸载本插件即可恢复。";
      return (owner==null?MessageBox.Show(note,title,MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No):
        MessageBox.Show(owner,note,title,MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No))==MessageBoxResult.Yes;
    }
    internal static Report Manage(string path,bool install,bool overwrite,bool? pause,Window owner,Action<int,string> status,bool warningsAccepted=false) {
      var info=Engine.Inspect(path);
      if(info.State==Mode.Unsupported||info.State==Mode.NotFound)throw new IOException(info.Detail);
      if(info.State==Mode.Repair&&!overwrite)throw new IOException(info.Detail);
      bool requested=install&&(pause??info.Paused);
      if(!overwrite&&(install&&info.State==Mode.Installed&&info.Paused==requested || !install&&info.State==Mode.Clean))return info;
      if(install&&!(info.State==Mode.Installed&&!overwrite)&&!warningsAccepted){
        if(!WarningDialogs.ConfirmAll(owner))throw new OperationCanceledException();
      }
      if(requested&&!info.Paused&&!ConfirmPause(owner,info.Root))throw new OperationCanceledException();
      string op=overwrite?"覆盖安装":info.State==Mode.Installed&&install?"应用设置":install?(info.State==Mode.Upgrade?"更新":"安装"):"卸载";
      status(2,"检查安装文件和正在运行的客户端…");
      var baseline=Engine.ValidateInputs(info.Root,overwrite);
      Engine.CheckRecovery(info.Root);
      if(overwrite){
        if(!ConfirmReplace(owner,info.Root))throw new OperationCanceledException();
        if(Engine.ValidateInputs(info.Root,true)!=baseline)throw new IOException("文件在确认期间已变化，已取消。");
      }
      Host.RequireExit(info.Root,op,(action,exe,ids)=>ConfirmExit.Ask(owner,action,exe,ids),
        ()=>Engine.ValidateInputs(info.Root,overwrite)==baseline);
      return Engine.Apply(info.Root,install,status,overwrite?baseline:null,requested);
    }
    [STAThread] public static int Main(string[] args) {
      InstallPath.Initialize();
      if(Console.IsOutputRedirected)try{Console.OutputEncoding=new System.Text.UTF8Encoding(false);}catch{}
      if(args.Length==1&&!args[0].StartsWith("--"))args=new[]{"--target",args[0]};
      bool? pause=null;
      bool warningsAccepted=false;
      var cleaned=new List<string>();
      foreach(var arg in args){
        if(arg=="--warnings-accepted"){warningsAccepted=true;continue;}
        cleaned.Add(arg);
      }
      args=cleaned.ToArray();
      if(args.Length==4&&(args[0]=="--install"||args[0]=="--overwrite")&&
         (args[1]=="--pause-updates"||args[1]=="--resume-updates")&&args[2]=="--target"){
        pause=args[1]=="--pause-updates";
        args=new[]{args[0],args[2],args[3]};
      }
      string folder=null;
      int index=Array.IndexOf(args,"--target");
      if(index>=0&&index+1<args.Length)folder=args[index+1];
      if(args.Length>0 && args[0]!="--install" && args[0]!="--uninstall" &&
         args[0]!="--status" && args[0]!="--overwrite" && args[0]!="--target")return 7;
      if(args.Length>0&&args[0]=="--target"&&args.Length!=2)return 7;
      bool overwrite=args.Length>0&&args[0]=="--overwrite";
      bool status=args.Length>0&&args[0]=="--status",install=overwrite||args.Length>0&&args[0]=="--install",remove=args.Length>0&&args[0]=="--uninstall";
      try {
        if(status||install||remove){
          if(args.Length!=3||args[1]!="--target"||String.IsNullOrWhiteSpace(folder)||
             !(args[0]=="--install"||args[0]=="--uninstall"||overwrite||args[0]=="--status"))return 7;
          var r=status?Engine.Inspect(folder):Manage(folder,install,overwrite,pause,null,(n,msg)=>Console.WriteLine(n+" "+msg),warningsAccepted);
          Console.WriteLine(r.State.ToString()+" "+r.Different+(r.Paused?" updates-paused":""));
          if(status)return r.State==Mode.Installed?0:r.State==Mode.Clean?10:r.State==Mode.Upgrade?11:12;
          return r.State==(install?Mode.Installed:Mode.Clean)?0:3;
        }
        var app=new Application();
        var ui=new Manager(folder??Engine.Locate());
        return app.Run(ui.Window);
      }catch(OperationCanceledException){Console.Error.WriteLine("Cancelled by user.");return 4;}
      catch(Exception ex){
        if(!status&&!install&&!remove)MessageBox.Show(ex.Message,"SuAutoFish",MessageBoxButton.OK,MessageBoxImage.Error);
        Console.Error.WriteLine(ex.Message);
        return ex is UnauthorizedAccessException?5:3;
      }
    }
  }
}
