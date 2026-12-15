import {useMemo} from 'react';
import type { FishingSessionEntry } from '../FishingReportPanel';
import {suSessions} from './stats';
import badge from './elsasani.png';

export function SuStatsRow({rows,day=false}:{rows:readonly FishingSessionEntry[];day?:boolean}) {
  const total=useMemo(()=>suSessions(rows),[rows]);
  if(!total.sessions.length)return null;
  return <div data-testid="su-stats-row" className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-[12px] border border-border bg-bg-elevated px-3 py-3 text-xs text-text-secondary tabular-nums">
    <div className="flex items-center gap-2 mr-auto">
      <img width={31} height={31} className="rounded-[10px]" src={badge} alt=""/>
      <div><strong className="text-text-primary text-sm">SuAutoFish</strong>
        <div>{day?'当日':'累计'} {total.sessions.length} 场 · 已计入鱼塘钓鱼{total.active?' · 进行中':''}</div>
      </div>
    </div>
    <span>钓获 <b className="text-text-primary">{total.catches}</b> 条</span>
    <span>抛竿 <b className="text-text-primary">{total.casts}</b> 次</span>
    <span>效率 <b className="text-text-primary">{total.cph}</b> 条/时</span>
    <span>成功率 <b className="text-text-primary">{total.rate}</b></span>
  </div>;
}

