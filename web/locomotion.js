/* Direction comes from actual screen movement: screen up is positive depth. */
(function(root){
  'use strict';
  const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
  const random=n=>{const v=Math.sin(n*127.1+311.7)*43758.5453;return v-Math.floor(v);};
  function targetAt(time,anchor,range,speed,low,high){
    const segment=Math.floor(time/(9/speed)),cycle=Math.floor(segment/4);
    const spread=range*(.72+random(cycle)*.28);
    const left=clamp(anchor-spread,low,high),right=clamp(anchor+spread,low,high);
    const far=Math.min(.1,.04+range*.25);
    return [{x:left,y:0},{x:left,y:far},{x:right,y:far},{x:right,y:0}][((segment%4)+4)%4];
  }
  function directionForDelta(dx,dy){
    if(Math.abs(dx)+Math.abs(dy)<1e-9)return null;
    return Math.abs(dx)>=Math.abs(dy)?(dx<0?'left':'right'):(dy>0?'up':'down');
  }
  function mediaStep(previous,sample,wallSeconds){
    const next={id:sample.id,time:sample.time};
    if(!previous||previous.id!==sample.id||sample.paused||!sample.ready||!Number.isFinite(sample.time))return {next,seconds:0};
    let elapsed=sample.time-previous.time;
    if(elapsed<0&&sample.duration>0&&previous.time>sample.duration*.75&&sample.time<sample.duration*.25)elapsed+=sample.duration;
    const rate=Math.max(.1,Number(sample.rate)||1),limit=Math.max(.08,wallSeconds*rate*2+.04);
    // Seeking or changing clips is a pose change, never distance travelled.
    if(elapsed<0||elapsed>limit)return {next,seconds:0};
    return {next,seconds:Math.min(elapsed,.1*rate)};
  }
  function advance(position,target,options){
    const {width,height,low,high,anchor,speed,dt,enabled,busy,previous}=options;
    let x=clamp(position.x,low,high),y=clamp(position.y,0,.1);
    if(!enabled)return {x,y,direction:null,moving:false};
    if(busy)return {x,y,direction:null,moving:false};
    const goal={x:clamp(target.x,low,high),y:clamp(target.y,0,.1)};
    const dx=(goal.x-x)*width,dy=(goal.y-y)*height;
    let axis;
    // Finish one axis before turning; diagonal targets never alternate feet every frame.
    if((previous==='left'||previous==='right')&&Math.abs(dx)>1&&Math.sign(dx)===(previous==='left'?-1:1))axis='x';
    else if((previous==='up'||previous==='down')&&Math.abs(dy)>1&&Math.sign(dy)===(previous==='up'?1:-1))axis='y';
    else axis=Math.abs(dx)>=Math.abs(dy)?'x':'y';
    const seconds=clamp(dt,0,.1),oldX=x,oldY=y;
    if(Math.abs(dx)>1||Math.abs(dy)>1){
      if(axis==='x')x+=clamp(goal.x-x,-.045*speed*seconds,.045*speed*seconds);
      else y+=clamp(goal.y-y,-.022*speed*seconds,.022*speed*seconds);
    }
    const direction=directionForDelta((x-oldX)*width,(y-oldY)*height);
    return {x,y,direction,moving:!!direction};
  }
  const api={targetAt,directionForDelta,advance,mediaStep};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.WhaleLocomotion=api;
})(typeof window!=='undefined'?window:globalThis);
