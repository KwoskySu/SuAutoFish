using System;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace SuAutoFish {
  internal static class ConfirmExit {
    // Each invocation has its own dialog. Neither app preferences, the
    // installation click, nor UAC authorization mean consent to terminate.
    internal static Window Create(Window owner,string operation,string exe,int[] ids) {
      Window alert;
      alert=(Window)Application.LoadComponent(new Uri("/SuAutoFish-0.1.7;component/StopPrompt.xaml",UriKind.Relative));
      if(owner!=null && owner.IsVisible) {
        alert.Owner=owner;
        alert.WindowStartupLocation=WindowStartupLocation.CenterOwner;
        alert.Icon=owner.Icon;
      }else{
        alert.WindowStartupLocation=WindowStartupLocation.CenterScreen;
        alert.ShowInTaskbar=true;
      }
      ((TextBlock)alert.FindName("Summary")).Text=operation+"前需要强制停止此目录的 MaaPetit";
      ((TextBox)alert.FindName("FileLocation")).Text=exe;
      ((TextBlock)alert.FindName("InstanceIds")).Text="进程 ID   "+String.Join("、",ids);
      var cancel=(Button)alert.FindName("CancelAction");
      var allow=(Button)alert.FindName("AllowAction");
      var check=(CheckBox)alert.FindName("Acknowledge");
      allow.Content="同意强制停止并"+operation;
      allow.IsEnabled=false;
      check.Checked+=(s,e)=>allow.IsEnabled=true;
      check.Unchecked+=(s,e)=>allow.IsEnabled=false;
      cancel.Click+=(s,e)=>alert.DialogResult=false;
      allow.Click+=(s,e)=>{if(check.IsChecked==true)alert.DialogResult=true;};
      alert.ContentRendered+=(s,e)=>{cancel.Focus();Keyboard.Focus(cancel);};
      return alert;
    }
    public static bool Ask(Window owner,string operation,string exe,int[] ids) {
      if(owner!=null&&!owner.Dispatcher.CheckAccess())
        return owner.Dispatcher.Invoke(()=>Ask(owner,operation,exe,ids));
      return Create(owner,operation,exe,ids).ShowDialog()==true;
    }
  }
}
