import {useEffect,useRef} from 'react';

// A local version of the site's dotted water surface. It never reads or
// controls the game and sleeps when the client is hidden.
export function Tide({light,still}:{light:boolean;still:boolean}) {
  const canvas=useRef<HTMLCanvasElement>(null);
  useEffect(()=>{
    const el=canvas.current;
    const parent=el?.parentElement;
    const ctx=el?.getContext('2d');
    if(!el||!parent||!ctx)return;
    const m=matchMedia('(prefers-reduced-motion: reduce)');
    let w=0,h=0,inside=false,px=0,py=0,targetX=0,targetY=0,force=0,phase=0,timer=0;
    const reduced=()=>still||m.matches;
    const paint=()=>{
      if(!w||!h)return;
      ctx.clearRect(0,0,w,h);
      const dots=new Path2D(),lights=new Path2D(),stars=new Path2D();
      const nx=Math.min(138,Math.ceil(w/8.8)),ny=Math.min(22,Math.max(9,Math.floor(h/12)));
      px+=(targetX-px)*.24; py+=(targetY-py)*.24;
      force+=((inside&&!reduced()?1:0)-force)*.22;
      for(let j=0;j<=ny;j++){
        const depth=j/ny;
        for(let i=0;i<=nx;i++){
          const u=(i/nx-.5)*(1+depth*.65)+.5;
          if(u<0||u>1)continue;
          const x=u*w;
          const wave=.11*Math.sin(u*9.7-phase-depth*2.5)+.036*Math.cos(u*14+phase*.7+depth);
          let y=h*(.21+depth*.62+wave);
          const r2=(x-px)**2+(y-py)**2;
          const lift=force*Math.exp(-r2/10900);
          y-=lift*22;
          const q=(i*89+j*131)%113;
          const radius=.55+depth*.67+lift*.45;
          const p=q<3?lights:dots;
          p.moveTo(x+radius,y); p.arc(x,y,radius,0,2*Math.PI);
          if(q===4 && (i+j)%3===0){
            const t=(2.3+Math.sin(phase*2.1+j))*(1+.4*lift);
            stars.moveTo(x,y-t*1.5);
            stars.quadraticCurveTo(x,y,x+t,y); stars.quadraticCurveTo(x,y,x,y+t*1.5);
            stars.quadraticCurveTo(x,y,x-t,y); stars.quadraticCurveTo(x,y,x,y-t*1.5);
          }
        }
      }
      ctx.fillStyle=light?'#247ba08c':'#89c7ff87';ctx.fill(dots);
      ctx.fillStyle=light?'#d88925':'#f7c95d';ctx.fill(lights);ctx.fill(stars);
    };
    const draw=()=>{
      clearTimeout(timer);
      if(document.hidden)return;
      paint();
      if(!reduced()){phase+=.023;timer=window.setTimeout(draw,55);}
    };
    const size=()=>{
      w=el.clientWidth; h=el.clientHeight;
      const scale=Math.min(devicePixelRatio||1,1.5);
      el.width=Math.round(w*scale);el.height=Math.round(h*scale);
      ctx.setTransform(scale,0,0,scale,0,0);paint();
    };
    const observer=new ResizeObserver(size);observer.observe(el);
    const move=(e:PointerEvent)=>{
      if(reduced())return;
      const r=el.getBoundingClientRect();
      inside=true;targetX=e.clientX-r.left;targetY=e.clientY-r.top;
      parent.style.setProperty('--glow-x',(targetX+r.left-parent.getBoundingClientRect().left)+'px');
      parent.style.setProperty('--glow-y',(e.clientY-parent.getBoundingClientRect().top)+'px');
    };
    const leave=()=>{inside=false;};
    parent.addEventListener('pointermove',move); parent.addEventListener('pointerleave',leave);
    document.addEventListener('visibilitychange',draw);m.addEventListener('change',draw);
    size();draw();
    return ()=>{
      observer.disconnect();clearTimeout(timer);parent.removeEventListener('pointermove',move);
      parent.removeEventListener('pointerleave',leave); document.removeEventListener('visibilitychange',draw);m.removeEventListener('change',draw);
    };
  },[light,still]);
  return <canvas className="sf-tide" ref={canvas} aria-hidden="true"/>;
}

