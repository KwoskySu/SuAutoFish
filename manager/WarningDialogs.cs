using System;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;

namespace SuAutoFish {
  internal static class WarningDialogs {
    const string SuafUrl = "https://github.com/KwoskySu/SuAutoFish";
    const string MaaUrl = "https://github.com/architect9331/MaaPetit";
    const string VideoUrl = "https://www.bilibili.com/video/BV1WXHQ65EyU";

    static Brush BrushOf(string hex) {
      var b = new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex));
      b.Freeze();
      return b;
    }

    static Hyperlink Link(string text, string url) {
      var link = new Hyperlink(new Run(text)) {
        NavigateUri = new Uri(url),
        Foreground = BrushOf("#7CD4FF"),
        ToolTip = url
      };
      link.RequestNavigate += (s, e) => {
        try {
          Process.Start(new ProcessStartInfo(e.Uri.AbsoluteUri) { UseShellExecute = true });
        } catch {
        }
        e.Handled = true;
      };
      return link;
    }

    static TextBlock Paragraph(params Inline[] inlines) {
      var tb = new TextBlock {
        TextWrapping = TextWrapping.Wrap,
        Foreground = BrushOf("#E6F0FF"),
        FontSize = 13.5,
        LineHeight = 22,
        Margin = new Thickness(0, 0, 0, 10)
      };
      tb.Inlines.AddRange(inlines);
      return tb;
    }

    static TextBlock Item(string lead, params Inline[] rest) {
      var tb = new TextBlock {
        TextWrapping = TextWrapping.Wrap,
        Foreground = BrushOf("#E6F0FF"),
        FontSize = 13.5,
        LineHeight = 22,
        Margin = new Thickness(0, 0, 0, 10)
      };
      tb.Inlines.Add(new Bold(new Run(lead)) { Foreground = BrushOf("#FFD88A") });
      tb.Inlines.AddRange(rest);
      return tb;
    }

    static TextBlock Heading(string text) {
      return new TextBlock {
        Text = text,
        Foreground = BrushOf("#FFCD82"),
        FontWeight = FontWeights.Bold,
        FontSize = 14.5,
        TextWrapping = TextWrapping.Wrap,
        Margin = new Thickness(0, 8, 0, 6)
      };
    }

    static ControlTemplate RoundButtonTemplate(string bg, string disabledBg, string border) {
      var factory = new FrameworkElementFactory(typeof(Border));
      factory.SetValue(Border.CornerRadiusProperty, new CornerRadius(19));
      factory.SetValue(Border.BackgroundProperty, BrushOf(bg));
      factory.SetValue(Border.BorderThicknessProperty, new Thickness(1));
      factory.SetValue(Border.BorderBrushProperty, BrushOf(border));
      factory.SetValue(Border.PaddingProperty, new Thickness(18, 0, 18, 0));
      var cp = new FrameworkElementFactory(typeof(ContentPresenter));
      cp.SetValue(FrameworkElement.HorizontalAlignmentProperty, HorizontalAlignment.Center);
      cp.SetValue(FrameworkElement.VerticalAlignmentProperty, VerticalAlignment.Center);
      factory.AppendChild(cp);

      var tpl = new ControlTemplate(typeof(Button)) { VisualTree = factory };
      var disabledTrigger = new Trigger { Property = UIElement.IsEnabledProperty, Value = false };
      disabledTrigger.Setters.Add(new Setter(Border.BackgroundProperty, BrushOf(disabledBg)));
      disabledTrigger.Setters.Add(new Setter(UIElement.OpacityProperty, 0.55));
      tpl.Triggers.Add(disabledTrigger);
      return tpl;
    }

    static bool ShowStep(Window owner, int step, int total, string title, string subtitle, Action<StackPanel> fillBody) {
      var win = new Window {
        Title = "SuAutoFish · 安装前警告确认 (" + step + "/" + total + ")",
        Width = 650,
        Height = 560,
        Background = BrushOf("#101D3C"),
        Foreground = BrushOf("#FFF8E9"),
        ResizeMode = ResizeMode.NoResize,
        WindowStartupLocation = owner != null && owner.IsVisible ? WindowStartupLocation.CenterOwner : WindowStartupLocation.CenterScreen,
        ShowInTaskbar = owner == null || !owner.IsVisible,
        FontFamily = new FontFamily("Microsoft YaHei UI"),
        FontSize = 13
      };
      if (owner != null && owner.IsVisible) {
        win.Owner = owner;
        win.Icon = owner.Icon;
      }

      var root = new Grid { Margin = new Thickness(24, 20, 24, 20) };
      root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
      root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
      root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
      root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });

      var header = new StackPanel();
      header.Children.Add(new TextBlock {
        Text = "SUAUTOFISH   /   安装前必读警示   (" + step + " / " + total + ")",
        Foreground = BrushOf("#FFCD82"),
        FontWeight = FontWeights.Bold,
        FontSize = 12
      });
      header.Children.Add(new TextBlock {
        Text = title,
        Foreground = BrushOf("#FFF7E8"),
        FontWeight = FontWeights.Bold,
        FontSize = 21,
        Margin = new Thickness(0, 6, 0, 4)
      });
      header.Children.Add(new TextBlock {
        Text = subtitle,
        Foreground = BrushOf("#A8C0E0"),
        FontSize = 12.5,
        Margin = new Thickness(0, 0, 0, 12),
        TextWrapping = TextWrapping.Wrap
      });
      Grid.SetRow(header, 0);
      root.Children.Add(header);

      var card = new Border {
        CornerRadius = new CornerRadius(14),
        Background = BrushOf("#1A2B51"),
        BorderBrush = BrushOf("#4088BCEE"),
        BorderThickness = new Thickness(1),
        Padding = new Thickness(16, 14, 16, 14)
      };
      var scroll = new ScrollViewer { VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
      var body = new StackPanel();
      fillBody(body);
      scroll.Content = body;
      card.Child = scroll;
      Grid.SetRow(card, 1);
      root.Children.Add(card);

      var ack = new CheckBox {
        IsChecked = false,
        Content = "我已完整阅读以上「" + title + "」，确认遵守并自行承担全部责任",
        Foreground = BrushOf("#FFF8E9"),
        FontWeight = FontWeights.SemiBold,
        Margin = new Thickness(2, 14, 2, 14),
        VerticalContentAlignment = VerticalAlignment.Center,
        Cursor = Cursors.Hand
      };
      Grid.SetRow(ack, 2);
      root.Children.Add(ack);

      var buttons = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
      var cancelBtn = new Button {
        Content = "取消安装",
        MinWidth = 96,
        Height = 38,
        Margin = new Thickness(0, 0, 12, 0),
        IsCancel = true,
        IsDefault = true,
        Cursor = Cursors.Hand,
        Foreground = BrushOf("#FFF8E9"),
        FontWeight = FontWeights.SemiBold,
        Template = RoundButtonTemplate("#2B4168", "#233452", "#50BBDDFF")
      };
      var nextBtn = new Button {
        Content = step < total ? "确认并继续 (" + step + "/" + total + ")" : "确认遵守并承担责任，继续安装",
        MinWidth = 156,
        Height = 38,
        IsEnabled = false,
        Cursor = Cursors.Hand,
        Foreground = BrushOf("#1F1A2E"),
        FontWeight = FontWeights.Bold,
        Template = RoundButtonTemplate("#FFD07D", "#4F5A6E", "#FFD07D")
      };

      ack.Checked += (s, e) => nextBtn.IsEnabled = true;
      ack.Unchecked += (s, e) => nextBtn.IsEnabled = false;
      cancelBtn.Click += (s, e) => win.DialogResult = false;
      nextBtn.Click += (s, e) => {
        if (ack.IsChecked == true) win.DialogResult = true;
      };
      win.ContentRendered += (s, e) => {
        cancelBtn.Focus();
        Keyboard.Focus(cancelBtn);
      };

      buttons.Children.Add(cancelBtn);
      buttons.Children.Add(nextBtn);
      Grid.SetRow(buttons, 3);
      root.Children.Add(buttons);

      win.Content = root;
      return win.ShowDialog() == true;
    }

    public static bool ConfirmAll(Window owner) {
      if (!Environment.UserInteractive) return false;
      if (owner != null && !owner.Dispatcher.CheckAccess()) {
        return owner.Dispatcher.Invoke(() => ConfirmAll(owner));
      }

      if (!ShowStep(owner, 1, 5, "免责声明条款", "使用本插件前，请先阅读并确认遵守以下免责声明：", body => {
        body.Children.Add(Item(
          "1. 完全免费与非官方属性：",
          new Run("suautofish 是完全免费使用的，为修改版策略，非官方，官方不负责维护，建议您优先使用官方客户端。"),
          new LineBreak(),
          new Run("   SuAutoFish 开源地址："), Link(SuafUrl, SuafUrl),
          new LineBreak(),
          new Run("   MaaPetit 官方开源地址："), Link(MaaUrl, MaaUrl)
        ));
        body.Children.Add(Item(
          "2. 严格禁止跨群与跨项目传播：",
          new Run("请不要在 MAA 官群进行传播，请不要在其他修改策略下进行传播，请不要在其他钓鱼策略下进行传播；同时请勿将本修改版产生的报错、日志或问题提交至 MaaPetit 官方群或官方 Issue 渠道。")
        ));
        body.Children.Add(Item(
          "3. 严禁商业用途与二次倒卖：",
          new Run("本项目永久免费开源，严禁任何个人或组织用于收费售卖、付费引流、代挂牟利、平台转卖或捆绑推广；若您通过付费渠道获得本插件，说明您已上当受骗，请立即退款并举报。")
        ));
        body.Children.Add(Item(
          "4. 开源协议与维护声明：",
          new Run("本项目采用 GNU Affero General Public License v3.0 (AGPL-3.0) 开源协议发布，按“现状（AS-IS）”提供，不提供任何形式的明示或默示担保及售后承诺，并可能随时停止维护。")
        ));
      })) return false;

      if (!ShowStep(owner, 2, 5, "插件声明条款", "关于效率预期、版本限制、自动更新与维护状态的重要说明：", body => {
        body.Children.Add(Item(
          "1. 完全免费使用：",
          new Run("suautofish 是完全免费使用的，不含任何付费功能、卡密验证或会员限制。")
        ));
        body.Children.Add(Item(
          "2. 效率预期与定位说明：",
          new Run("若您的内陆渔池效率在使用 MAA 最新版本的效率高于 200+ 条/小时，我们不建议您使用 suautofish。suautofish 是基于原 MAA 模型与决策的修改版本，我们同样不去保证 200+/小时，我们期望通过更贪婪更激进的算法与策略，在完全安全与保证较低运行配置的前提下，仅协助您靠近长时间的 200+/小时目标。")
        ));
        body.Children.Add(Item(
          "3. 严格版本限制（仅限 0.2.6-beta.8）：",
          new Run("基于 0.2.6-beta.8 版本进行，仅支持 MaaPetit 0.2.6-beta.8 版本安装插件，若非 0.2.6-beta.8 版本则不允许进行安装（不提供全量安装，也不会强行替换其他版本客户端）。")
        ));
        body.Children.Add(Item(
          "4. 关于更新：",
          new Run("该项目随时停止维护与更新，建议您持续跟踪使用 MAA 最新版本。"),
          new LineBreak(),
          new Run("   MAA 官方开源地址："), Link(MaaUrl, MaaUrl)
        ));
        body.Children.Add(Item(
          "5. 自动更新冲突与还原说明：",
          new Run("若 MaaPetit 执行自动更新或手动升级至其他版本，插件组件可能失效或冲突；如需升级官方新版，请先通过本安装器执行「一键卸载」恢复原版（历史渔获与自动流配置将保留）。")
        ));
      })) return false;

      if (!ShowStep(owner, 3, 5, "安全性警告条款", "请确认代码及程序来源安全、本地校验与权限用途后再执行安装：", body => {
        body.Children.Add(Item(
          "1. 安装前核验源码与封装应用：",
          new Run("请在安装之前仔细检查项目源代码及封装应用："),
          new LineBreak(),
          new Run("   开源代码仓库："), Link(SuafUrl, SuafUrl)
        ));
        body.Children.Add(Item(
          "2. 来源鉴别与完整性校验：",
          new Run("本安装器内置本机 SHA-256 完整性校验，切勿从不明网盘、二次打包或来路不明的群文件获取本程序，以防被篡改或植入恶意软件。")
        ));
        body.Children.Add(Item(
          "3. 零注入与隐私安全说明：",
          new Run("本插件仅基于画面识别与键鼠模拟执行自动化操作，不注入游戏进程、不读取游戏内存、不收集账号密码或隐私信息，也不会在未经您操作的情况下主动向第三方上传您的配置或渔获数据。")
        ));
        body.Children.Add(Item(
          "4. 安全软件误报与权限说明：",
          new Run("因安装包采用单文件封装及替换本地组件，部分杀毒软件可能产生启发式误报；安装时若请求管理员权限仅用于写入受保护目录，请在确认信任来源后再放行。")
        ));
      })) return false;

      if (!ShowStep(owner, 4, 5, "责任危害警告", "安装与使用前请仔细了解账号安全、数据、控键与硬件责任风险：", body => {
        body.Children.Add(Item(
          "1. 游戏规则与账号处罚风险：",
          new Run("本插件仍基于画面识别与模拟键鼠输入执行自动钓鱼操作，属于第三方非官方修改策略，使用自动化辅助工具可能违反目标游戏的用户协议或行为规范。使用本插件可能引发包括但不限于游戏警告、功能限制、收益扣除、临时或永久封禁等账号处罚风险，开发者无法且不保证账号零风险。")
        ));
        body.Children.Add(Item(
          "2. 程序异常与数据丢失风险：",
          new Run("本插件会修改目标目录下的 MaaPetit 0.2.6-beta.8 桌面程序与鱼塘策略组件。尽管安装器具备本机校验、原子替换与自动备份（SuAutoFish-backups）机制，但仍可能因系统环境、权限、安全软件拦截或异常断电导致程序崩溃、任务中断、配置异常或渔获记录丢失，请在安装与运行前自行做好重要数据备份。")
        ));
        body.Children.Add(Item(
          "3. 挂机失控与键鼠接管风险：",
          new Run("任务运行期间会持续接管游戏窗口键鼠焦点，若遇游戏弹窗、断线重连、分辨率/缩放变化或后台软件抢占焦点，可能导致误操作或角色异常移动；运行前请牢记停止快捷键并在异常时及时人工接管。")
        ));
        body.Children.Add(Item(
          "4. 硬件负载与运行稳定性风险：",
          new Run("长时间挂机及手动启用 DirectML 显卡加速可能持续增加 GPU/CPU 负载与发热量，并与部分显卡驱动、HDR、远程桌面或系统更新存在兼容性差异，可能造成画面卡顿、掉帧或程序无响应。")
        ));
        body.Children.Add(Item(
          "5. 全部责任自担声明：",
          new Run("下载、安装、运行或二次编译本插件完全出于您的个人自愿选择；因使用本插件产生的一切直接或间接后果（包括账号风险、虚拟财产损失、数据损毁、设备异常及效率未达预期等）均由您本人独立承担全部法律与经济责任，开发者及原项目（MaaPetit）官方不承担任何责任或赔偿义务。")
        ));
      })) return false;

      if (!ShowStep(owner, 5, 5, "您可能会遇到的问题与使用说明", "继续前请悉知效率波动原因、显卡加速说明、策略推荐与排查建议：", body => {
        body.Children.Add(Heading("1. 您可能会遇到的问题：为什么更新 suautofish 后，使用原来的策略效率变差了？"));
        body.Children.Add(Paragraph(
          new Run("可能是以下的原因："),
          new LineBreak(),
          new Run("（1）我们修改的策略更烂了"),
          new LineBreak(),
          new Run("（2）MAA 版本的模型发生了改变，我们先前的策略并未改变，导致部分修改的策略行为变得不再可控"),
          new LineBreak(),
          new Run("（3）一定是开发者为了推新的难用的策略改的，当然，并不是"),
          new LineBreak(),
          new Run("（4）suautofish 的屎山代码发力了")
        ));
        body.Children.Add(Heading("2. 显卡加速优化是什么？"));
        body.Children.Add(Paragraph(
          new Run("显卡加速优化：在 DirectML 上并行识别同帧鱼塘水域和鱼影，为 suautofish 推出的非必要性内容，该项优化具备安全性，但并无突破性进展，在不开启就实现目标的情况下，我们不建议您开启。")
        ));
        body.Children.Add(Heading("3. suautofish 策略选择与实测参考"));
        body.Children.Add(Paragraph(
          new Run("如果您根据实际情况确认使用 suautofish 插件策略，我们推荐您从最新版本 0.1.7 两个策略（Oizys / Praxidike）进行试用，测试过程中该两项均具备长时间运行与多环境稳定性。"),
          new LineBreak(),
          new Run("测试使用方案：【星布谷地手动钓鱼鱼塘+挂机捕虫场-哔哩哔哩】 "),
          Link(VideoUrl, VideoUrl),
          new LineBreak(),
          new Run("多设备 8 小时测试平均值为：195-210 条/小时。")
        ));
        body.Children.Add(Heading("4. 推荐运行环境与排查建议"));
        body.Children.Add(Paragraph(
          new Run("建议保持游戏为 16:9 窗口化（如 1920×1080）、关闭遮挡画面的浮窗及系统自动息屏/休眠；若遇效率异常或连续空竿，请优先检查画质光照、分辨率设置、是否误开显卡加速以及右上角是否选对目标策略（下次启动任务生效），必要时可先卸载恢复原版对比排查。")
        ));
      })) return false;

      return true;
    }
  }
}
