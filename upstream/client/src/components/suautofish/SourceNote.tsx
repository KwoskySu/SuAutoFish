import { ExternalLink, Github, Layers3, LibraryBig, MonitorCheck, PackageOpen, ShieldCheck } from 'lucide-react';
import { openUrl } from '@tauri-apps/plugin-opener';
import { isTauri } from '@/utils/paths';
import { useState } from 'react';

export const upstreamUrl='https://github.com/architect9331/MaaPetit';
export const sourceUrl='https://github.com/KwoskySu/SuAutoFish';
export const releaseUrl=sourceUrl+'/releases/tag/v0.1.4';

export function SourceLink({mode='compact'}:{mode?:'compact'|'full'|'release'}) {
  const [failed,setFailed]=useState(false);
  const release=mode==='release';
  const href=release?releaseUrl:sourceUrl;
  const label=release?'纯策略版 v0.1.4 · 安装包与说明':'SuAutoFish 项目源码';
  return <a href={href} aria-label={label} title={href}
    target="_blank" rel="noreferrer noopener" className={'sf-source-git sf-source-'+mode}
    onClick={e=>{
      if(!isTauri())return;
      e.preventDefault();
      void openUrl(href).then(()=>setFailed(false)).catch(()=>setFailed(true));
    }}>
    {release?<PackageOpen size={14} aria-hidden="true"/>:<Github size={14} aria-hidden="true"/>}
    {failed||mode==='full'?<span>{href}</span>:release?<span>{label}</span>:
      <><span className="sf-source-url">github.com/KwoskySu/SuAutoFish</span><span className="sf-source-short">策略源码</span></>}
    <ExternalLink size={11} aria-hidden="true"/>
  </a>;
}
const upstreamOverlay=upstreamUrl+'/blob/065f35c6f3b6cb6c84cffa65d2f37b6a9ce92cec/client/src-tauri/src/commands/fishing_overlay.rs';
export function ProjectLink({full=false,code=false}:{full?:boolean;code?:boolean}){
  const [failed,set]=useState(false);
  const href=code?upstreamOverlay:upstreamUrl;
  return <a className="sf-project" aria-label={code?'查看原版悬浮窗实现':'MaaPetit 原项目'} href={href} title={href}
    target="_blank" rel="noreferrer noopener"
    onClick={e=>{
      if(isTauri()){
        e.preventDefault();
        void openUrl(href).catch(()=>{set(true);});
      }
    }}>
      {failed?'请复制地址 '+href:code?'查看原版悬浮窗实现':full?href:'原项目'} <ExternalLink size={12}/>
    </a>;
}

export function SourceNote() {
  return <div className="sf-scroll sf-source-info">
    <h3><LibraryBig/>MaaPetit 鱼塘钓鱼二次修改版</h3>
    <p>SuAutoFish 0.1.4 是基于 MaaPetit 原版鱼塘钓鱼策略的非官方修改版，包含沿线斜走、甩狙抛竿和渔获展示。其他钓鱼模式仍使用原版逻辑。</p>
    <ProjectLink full/>
    <h3><Github/>SuAutoFish 项目源码</h3>
    <p>项目代码以 AGPL-3.0-only 许可开源，包含桌面界面、三套鱼塘策略和安装器。GitHub 提供纯策略安装包。右上角可选择 0.1.4、0.1.3 或 0.1.2，切换策略无需重新安装。</p>
    <div className="sf-source-links">
      <SourceLink mode="full"/>
      <SourceLink mode="release"/>
    </div>
    <h3><Layers3/>遮罩如何显示</h3>
    <p>遮罩使用 MaaPetit 的 Tauri 悬浮窗，在游戏客户区上方显示独立的透明置顶窗口。遮罩本身不注入游戏进程，也不读取游戏内存。</p>
    <p>数据来自本机本局的渔获账本和钓鱼日志。显示层不接收鼠标点击，不主动抢焦点，窗口最小化或任务结束时会隐藏。</p>
    <ProjectLink code/>
    <h3><MonitorCheck/>控制与数据</h3>
    <p>在「策略设置 → 游戏遮罩」中可以关闭遮罩或单独选择内容。停止键仅在塘线钓鱼时额外注册，支持修改。</p>
    <p>本页不会自动启用联网同步。已在其他软件中开启的数据上报仍遵循各自设置。</p>
    <div className="sf-notice-box"><ShieldCheck size={17}/><p>遮罩只负责显示。自动钓鱼仍使用 Maa 的画面识别和模拟输入，使用前请确认游戏规则，无法保证账号零风险。</p></div>
  </div>;
}

