import { useEffect, useState, type ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, ExternalLink, ShieldAlert, XCircle } from 'lucide-react';
import { openUrl } from '@tauri-apps/plugin-opener';
import { exit } from '@tauri-apps/plugin-process';
import { isTauri } from '@/utils/paths';

const STORAGE_KEY = 'suautofish_startup_warning_ack_v017_beta8_r3';
const SUAUTOFISH_URL = 'https://github.com/KwoskySu/SuAutoFish';
const MAAPETIT_URL = 'https://github.com/architect9331/MaaPetit';
const VIDEO_URL = 'https://www.bilibili.com/video/BV1WXHQ65EyU';

function ExtLink({ href, label }: { href: string; label?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="inline-flex items-center gap-1 text-sky-300 hover:text-sky-200 underline underline-offset-2 break-all"
      onClick={(e) => {
        if (!isTauri()) return;
        e.preventDefault();
        void openUrl(href).catch(() => {});
      }}
    >
      <span>{label ?? href}</span>
      <ExternalLink className="w-3.5 h-3.5 shrink-0" />
    </a>
  );
}

interface StepSpec {
  id: number;
  title: string;
  subtitle: string;
  content: ReactNode;
}

const STEPS: StepSpec[] = [
  {
    id: 1,
    title: '免责声明条款',
    subtitle: '进入应用前，请完整阅读并确认遵守以下免责声明条款',
    content: (
      <div className="space-y-3 text-sm leading-relaxed text-slate-200">
        <p>
          <strong className="text-amber-300">1. 完全免费与非官方属性：</strong>
          <code className="text-amber-300">suautofish</code> 是完全免费使用的，为修改版策略，非官方，官方不负责维护，建议您优先使用官方客户端。
          <br />
          SuAutoFish 开源地址：<ExtLink href={SUAUTOFISH_URL} />
          <br />
          MaaPetit 官方开源地址：<ExtLink href={MAAPETIT_URL} />
        </p>
        <p>
          <strong className="text-amber-300">2. 严格禁止跨群与跨项目传播：</strong>
          请不要在 MAA 官群进行传播，请不要在其他修改策略下进行传播，请不要在其他钓鱼策略下进行传播；同时请勿将本修改版产生的报错、日志或问题提交至 MaaPetit 官方群或官方 Issue 渠道。
        </p>
        <p>
          <strong className="text-amber-300">3. 严禁商业用途与二次倒卖：</strong>
          本项目永久免费开源，严禁任何个人或组织用于收费售卖、付费引流、代挂牟利、平台转卖或捆绑推广；若您通过付费渠道获得本插件，说明您已上当受骗，请立即退款并举报。
        </p>
        <p>
          <strong className="text-amber-300">4. 开源协议与维护声明：</strong>
          本项目采用 GNU Affero General Public License v3.0 (AGPL-3.0) 开源协议发布，按“现状（AS-IS）”提供，不提供任何形式的明示或默示担保及售后承诺，并可能随时停止维护。
        </p>
      </div>
    ),
  },
  {
    id: 2,
    title: '插件声明条款',
    subtitle: '请悉知效率预期、0.2.6-beta.8 版本限制、自动更新与维护政策',
    content: (
      <div className="space-y-3 text-sm leading-relaxed text-slate-200">
        <p>
          <strong className="text-amber-300">1. 完全免费使用：</strong>
          <code className="text-amber-300">suautofish</code> 是完全免费使用的，不含任何付费功能、卡密验证或会员限制。
        </p>
        <p>
          <strong className="text-amber-300">2. 效率预期与定位说明：</strong>
          若您的内陆渔池效率在使用 MAA 最新版本的效率高于 200+ 条/小时，我们不建议您使用{' '}
          <code className="text-amber-300">suautofish</code>。
          <code className="text-amber-300">suautofish</code> 是基于原 MAA 模型与决策的修改版本，我们同样不去保证 200+/小时，我们期望通过更贪婪更激进的算法与策略，在完全安全与保证较低运行配置的前提下，仅协助您靠近长时间的 200+/小时目标。
        </p>
        <p>
          <strong className="text-amber-300">3. 严格版本限制（仅限 0.2.6-beta.8）：</strong>
          基于 <code className="text-amber-300">0.2.6-beta.8</code> 版本进行，仅支持 MaaPetit{' '}
          <code className="text-amber-300">0.2.6-beta.8</code> 版本安装插件，若非{' '}
          <code className="text-amber-300">0.2.6-beta.8</code> 版本则不允许安装（不提供全量安装，也不会强行替换其他版本客户端）。
        </p>
        <p>
          <strong className="text-amber-300">4. 关于更新：</strong>
          该项目随时停止维护与更新，建议您持续跟踪使用 MAA 最新版本，MAA 官方开源地址：<ExtLink href={MAAPETIT_URL} />
        </p>
        <p>
          <strong className="text-amber-300">5. 自动更新冲突与还原说明：</strong>
          若 MaaPetit 执行自动更新或手动升级至其他版本，插件组件可能失效或冲突；如需升级官方新版，请先通过本安装器执行「一键卸载」恢复原版（历史渔获与自动流配置将保留）。
        </p>
      </div>
    ),
  },
  {
    id: 3,
    title: '安全性警告条款',
    subtitle: '请在继续使用前核验代码来源、本机校验与隐私权限说明',
    content: (
      <div className="space-y-3 text-sm leading-relaxed text-slate-200">
        <p>
          <strong className="text-amber-300">1. 安装前核验源码与封装应用：</strong>
          请在安装与使用之前仔细检查项目源代码及封装应用：
          <br />
          SuAutoFish 开源仓库：<ExtLink href={SUAUTOFISH_URL} />
        </p>
        <p>
          <strong className="text-amber-300">2. 来源鉴别与完整性校验：</strong>
          本安装器内置本机 SHA-256 完整性校验，切勿从不明网盘、二次打包或来路不明的群文件获取本程序，以防被篡改或植入恶意软件。
        </p>
        <p>
          <strong className="text-amber-300">3. 零注入与隐私安全说明：</strong>
          本插件仅基于画面识别与键鼠模拟执行自动化操作，不注入游戏进程、不读取游戏内存、不收集账号密码或隐私信息，也不会在未经您操作的情况下主动向第三方上传您的配置或渔获数据。
        </p>
        <p>
          <strong className="text-amber-300">4. 安全软件误报与权限说明：</strong>
          因安装包采用单文件封装及替换本地组件，部分杀毒软件可能产生启发式误报；安装时若请求管理员权限仅用于写入受保护目录，请在确认信任来源后再放行。
        </p>
      </div>
    ),
  },
  {
    id: 4,
    title: '责任危害警告',
    subtitle: '进入前请仔细了解账号安全、数据、控键与硬件责任风险',
    content: (
      <div className="space-y-3 text-sm leading-relaxed text-slate-200">
        <p>
          <strong className="text-amber-300">1. 游戏规则与账号处罚风险：</strong>
          本插件仍基于画面识别与模拟键鼠输入执行自动钓鱼操作，属于第三方非官方修改策略，使用自动化辅助工具可能违反目标游戏的用户协议或行为规范。使用本插件可能引发包括但不限于游戏警告、功能限制、收益扣除、临时或永久封禁等账号处罚风险，开发者无法且不保证账号零风险。
        </p>
        <p>
          <strong className="text-amber-300">2. 程序异常与数据丢失风险：</strong>
          本插件会修改目标目录下的 MaaPetit <code className="text-amber-300">0.2.6-beta.8</code> 桌面程序与鱼塘策略组件。尽管安装器具备本机校验、原子替换与自动备份（SuAutoFish-backups）机制，但仍可能因系统环境、权限、安全软件拦截或异常断电导致程序崩溃、任务中断、配置异常或渔获记录丢失，请在安装与运行前自行做好重要数据备份。
        </p>
        <p>
          <strong className="text-amber-300">3. 挂机失控与键鼠接管风险：</strong>
          任务运行期间会持续接管游戏窗口键鼠焦点，若遇游戏弹窗、断线重连、分辨率/缩放变化或后台软件抢占焦点，可能导致误操作或角色异常移动；运行前请牢记停止快捷键并在异常时及时人工接管。
        </p>
        <p>
          <strong className="text-amber-300">4. 硬件负载与运行稳定性风险：</strong>
          长时间挂机及手动启用 DirectML 显卡加速可能持续增加 GPU/CPU 负载与发热量，并与部分显卡驱动、HDR、远程桌面或系统更新存在兼容性差异，可能造成画面卡顿、掉帧或程序无响应。
        </p>
        <p>
          <strong className="text-amber-300">5. 全部责任自担声明：</strong>
          下载、安装、运行或二次编译本插件完全出于您的个人自愿选择；因使用本插件产生的一切直接或间接后果（包括账号风险、虚拟财产损失、数据损毁、设备异常及效率未达预期等）均由您本人独立承担全部法律与经济责任，开发者及原项目（MaaPetit）官方不承担任何责任或赔偿义务。
        </p>
      </div>
    ),
  },
  {
    id: 5,
    title: '您可能会遇到的问题与使用说明',
    subtitle: '请阅读效率波动原因、显卡加速说明、0.1.7 策略建议与排查说明',
    content: (
      <div className="space-y-3.5 text-sm leading-relaxed text-slate-200">
        <div className="space-y-1.5">
          <h4 className="font-semibold text-amber-300">
            1. 您可能会遇到的问题：为什么更新 suautofish 后，使用原来的策略效率变差了？
          </h4>
          <p className="text-slate-300">可能是以下的原因：</p>
          <ol className="list-decimal list-inside space-y-1 text-slate-200 pl-1">
            <li>我们修改的策略更烂了</li>
            <li>MAA 版本的模型发生了改变，我们先前的策略并未改变，导致部分修改的策略行为变得不再可控</li>
            <li>一定是开发者为了推新的难用的策略改的，当然，并不是</li>
            <li>suautofish 的屎山代码发力了</li>
          </ol>
        </div>

        <div className="space-y-1">
          <h4 className="font-semibold text-amber-300">2. 显卡加速优化是什么？</h4>
          <p>
            显卡加速优化：在 DirectML 上并行识别同帧鱼塘水域和鱼影，为{' '}
            <code className="text-amber-300">suautofish</code>{' '}
            推出的非必要性内容，该项优化具备安全性，但并无突破性进展，在不开启就实现目标的情况下，我们不建议您开启。
          </p>
        </div>

        <div className="space-y-1">
          <h4 className="font-semibold text-amber-300">3. suautofish 策略选择与实测参考</h4>
          <p>
            如果您根据实际情况确认使用 <code className="text-amber-300">suautofish</code>{' '}
            插件策略，我们推荐您从最新版本 <code className="text-amber-300">0.1.7</code>{' '}
            两个策略（Oizys / Praxidike）进行试用，测试过程中该两项均具备长时间运行与多环境稳定性。
          </p>
          <p>
            测试使用方案：【星布谷地手动钓鱼鱼塘+挂机捕虫场-哔哩哔哩】{' '}
            <ExtLink href={VIDEO_URL} />
          </p>
          <p className="text-emerald-300 font-medium">
            多设备 8 小时测试平均值为：195-210 条/小时。
          </p>
        </div>

        <div className="space-y-1">
          <h4 className="font-semibold text-amber-300">4. 推荐运行环境与排查建议</h4>
          <p>
            建议保持游戏为 16:9 窗口化（如 1920×1080）、关闭遮挡画面的浮窗及系统自动息屏/休眠；若遇效率异常或连续空竿，请优先检查画质光照、分辨率设置、是否误开显卡加速以及右上角是否选对目标策略（下次启动任务生效），必要时可先卸载恢复原版对比排查。
          </p>
        </div>
      </div>
    ),
  },
];

export function SuAutoFishStartupWarningModal() {
  const [open, setOpen] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(STORAGE_KEY) !== 'dismissed';
    } catch {
      return true;
    }
  });
  const [stepIndex, setStepIndex] = useState(0);
  const [agreed, setAgreed] = useState<boolean[]>(() => STEPS.map(() => false));
  const [dontRemind, setDontRemind] = useState(false);
  const [declineHint, setDeclineHint] = useState('');

  useEffect(() => {
    if (!open) return;
    const blockEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
      }
    };
    window.addEventListener('keydown', blockEsc, true);
    return () => window.removeEventListener('keydown', blockEsc, true);
  }, [open]);

  if (!open) return null;

  const current = STEPS[stepIndex];
  const isLast = stepIndex === STEPS.length - 1;
  const currentAgreed = agreed[stepIndex];
  const allAgreed = agreed.every(Boolean);

  const setCurrentAgreed = (checked: boolean) => {
    setDeclineHint('');
    setAgreed((prev) => prev.map((v, idx) => (idx === stepIndex ? checked : v)));
  };

  const handleDecline = () => {
    if (isTauri()) {
      void exit(0).catch(() => {
        setDeclineHint('未能自动退出应用，请手动关闭窗口。未确认遵守全部条款前无法进入。');
      });
      return;
    }
    setDeclineHint('您未确认遵守条款，无法进入应用。请阅读并确认全部条款，或关闭页面。');
  };

  const handleNextOrConfirm = () => {
    if (!currentAgreed) return;
    if (!isLast) {
      setStepIndex((i) => Math.min(STEPS.length - 1, i + 1));
      return;
    }
    if (!allAgreed) return;
    if (dontRemind) {
      try {
        window.localStorage.setItem(STORAGE_KEY, 'dismissed');
      } catch {
        // Ignore storage write failures cleanly
      }
    }
    setOpen(false);
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="suaf-startup-warning-title"
      className="fixed inset-0 z-[9999] flex items-center justify-center bg-slate-950/85 backdrop-blur-md p-4 select-text"
      onClick={(e) => e.stopPropagation()}
    >
      <div className="w-full max-w-2xl rounded-2xl border border-amber-400/35 bg-[#101D3C] text-slate-100 shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        <div className="px-6 pt-5 pb-4 border-b border-slate-700/70 bg-[#15254B]">
          <div className="flex items-center justify-between gap-3">
            <div className="inline-flex items-center gap-2 text-xs font-semibold tracking-wider uppercase text-amber-300">
              <ShieldAlert className="w-4 h-4" />
              <span>SuAutoFish 0.1.7 · 使用前强制声明 ({stepIndex + 1}/{STEPS.length})</span>
            </div>
            <div className="flex items-center gap-1.5">
              {STEPS.map((s, idx) => (
                <span
                  key={s.id}
                  className={
                    'h-2 rounded-full transition-all ' +
                    (idx === stepIndex
                      ? 'w-6 bg-amber-400'
                      : agreed[idx]
                        ? 'w-2.5 bg-emerald-400'
                        : 'w-2.5 bg-slate-600')
                  }
                />
              ))}
            </div>
          </div>
          <h2 id="suaf-startup-warning-title" className="mt-2 text-xl font-bold text-amber-50">
            {current.title}
          </h2>
          <p className="mt-1 text-xs text-slate-300">{current.subtitle}</p>
        </div>

        <div className="p-6 overflow-y-auto flex-1 bg-[#122042]">
          <div className="rounded-xl border border-slate-600/50 bg-[#1A2B51] p-4">
            {current.content}
          </div>
        </div>

        <div className="px-6 py-4 border-t border-slate-700/70 bg-[#15254B] space-y-3">
          <label className="flex items-start gap-2.5 cursor-pointer text-sm text-amber-50 font-medium">
            <input
              type="checkbox"
              checked={currentAgreed}
              onChange={(e) => setCurrentAgreed(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-amber-400 accent-amber-400 cursor-pointer shrink-0"
            />
            <span>
              我已完整阅读本页「{current.title}」，确认遵守全部内容并自行承担全部责任
            </span>
          </label>

          {isLast && (
            <label className="flex items-center gap-2.5 cursor-pointer text-xs text-slate-300 pl-0.5">
              <input
                type="checkbox"
                checked={dontRemind}
                onChange={(e) => setDontRemind(e.target.checked)}
                className="h-4 w-4 rounded border-slate-400 accent-sky-400 cursor-pointer shrink-0"
              />
              <span>不再提醒（已确认全部条款，下次进入应用不再弹出）</span>
            </label>
          )}

          {declineHint && (
            <div className="flex items-center gap-2 rounded-lg border border-rose-400/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200">
              <AlertTriangle className="w-4 h-4 shrink-0 text-rose-300" />
              <span>{declineHint}</span>
            </div>
          )}

          <div className="flex items-center justify-between gap-3 pt-1">
            <button
              type="button"
              onClick={handleDecline}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-rose-400/40 bg-rose-950/40 hover:bg-rose-900/50 text-rose-200 text-xs font-semibold cursor-pointer transition-colors"
            >
              <XCircle className="w-4 h-4" />
              <span>拒绝并退出</span>
            </button>

            <div className="flex items-center gap-2.5">
              {stepIndex > 0 && (
                <button
                  type="button"
                  onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
                  className="px-4 py-2 rounded-xl border border-slate-500/60 bg-slate-800/60 hover:bg-slate-700/70 text-slate-200 text-xs font-semibold cursor-pointer transition-colors"
                >
                  上一步
                </button>
              )}
              <button
                type="button"
                disabled={!currentAgreed || (isLast && !allAgreed)}
                onClick={handleNextOrConfirm}
                className="inline-flex items-center gap-1.5 px-5 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:bg-slate-600 disabled:text-slate-300 disabled:cursor-not-allowed text-slate-950 text-xs font-bold cursor-pointer transition-colors"
              >
                <CheckCircle2 className="w-4 h-4" />
                <span>
                  {isLast
                    ? '确认遵守并承担责任，进入应用'
                    : `确认本页并继续 (${stepIndex + 1}/${STEPS.length})`}
                </span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
