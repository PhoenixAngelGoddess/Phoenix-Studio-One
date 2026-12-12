/* Media-time plans for a real turn animation, with bounded segment playback. */
(function(root){
  'use strict';
  function planTurn(from,to,marks={down:0,left:1.625,up:2.75,right:3.625},cycle=6){
    if(from===to)return null;
    const start=marks[from]??0,end=marks[to]??0;
    const forward=(end-start+cycle)%cycle;
    const backward=(start-end+cycle)%cycle;
    const reverse=backward<forward;
    // Reverse frame zero is the last displayed frame, not the unrendered cycle endpoint.
    const begin=reverse?((cycle-1/24-start)%cycle+cycle)%cycle:start;
    const duration=reverse?backward:forward;
    return {reverse,start:begin,end:begin+duration,duration};
  }
  function gaitSettle(currentTime){
    const phase=((Number(currentTime)||0)%.5+.5)%.5;
    return Math.min(.16,Math.max(.045,.5-phase));
  }
  function walkPhase(direction){
    return ({down:38/24,left:8/24,up:2/24,right:47/24})[direction]??0;
  }
  function turnTravel(position,target,from,to,progress,dt,speed,reverse,limits){
    const order=['down','left','up','right'],a=order.indexOf(from),b=order.indexOf(to);
    const steps=reverse?(a-b+4)%4:(b-a+4)%4;
    const p=Math.max(0,Math.min(1,progress)),ease=p*p*(3-2*p);
    const angle=-Math.PI/2-a*Math.PI/2+(reverse?1:-1)*steps*Math.PI/2*ease;
    const gain=.45,seconds=Math.max(0,Math.min(.1,dt));
    const dx=Math.cos(angle)*.045*speed*seconds*gain,dy=Math.sin(angle)*.022*speed*seconds*gain;
    const toward=(delta,remaining)=>delta*remaining>0?Math.sign(delta)*Math.min(Math.abs(delta),Math.abs(remaining)):0;
    const origin=limits.turnOrigin;
    const goal=origin?{x:origin.x+(target.x-origin.x)*.25,y:origin.y+(target.y-origin.y)*.25}:target;
    return {x:Math.max(limits.low,Math.min(limits.high,position.x+toward(dx,goal.x-position.x))),
            y:Math.max(0,Math.min(.1,position.y+toward(dy,goal.y-position.y)))};
  }
  const api={planTurn,gaitSettle,turnTravel,walkPhase};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  else root.WhaleTransitions=api;
})(typeof window!=='undefined'?window:globalThis);
