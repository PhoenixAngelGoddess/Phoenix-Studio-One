/* Authored start / full gait / stop clips share measured phase boundaries. */
(function(root){
  'use strict';
  const directions=['down','left','up','right'];
  const smooth=t=>{t=Math.max(0,Math.min(1,t));return t*t*(3-2*t);};
  function turnPath(from,to){
    if(!directions.includes(from)||!directions.includes(to))throw Error('Unknown heading');
    const a=directions.indexOf(from),b=directions.indexOf(to),forward=(b-a+4)%4;
    const step=forward<=2?1:-1,path=[];
    for(let n=a;n!==b;){const next=(n+step+4)%4;path.push(directions[n]+'-'+directions[next]);n=next;}
    return path;
  }
  function validate(pack){
    if(pack?.version!==1)throw Error('Unsupported gait pack');
    for(const d of directions)for(const phase of ['start','loop','stop']){
      const clip=pack.walks?.[d]?.[phase];
      if(!clip?.url||!(clip.duration>0))throw Error('Missing '+d+' '+phase);
    }
    for(const d of directions)for(const t of directions){
      for(const key of turnPath(d,t))if(!pack.turns?.[key]?.url||!(pack.turns[key].duration>0))throw Error('Missing turn '+key);
    }
    return pack;
  }
  class Player {
    constructor(pack,host){
      this.pack=validate(pack);this.host=host;this.phase='stand';this.direction='down';
      this.current=null;this.pending=Promise.resolve();this.videos={};this.ready=true;
      for(const d of directions)for(const p of ['start','loop','stop'])this.add(d+'-'+p,pack.walks[d][p]);
      for(const [key,clip]of Object.entries(pack.turns))this.add('turn-'+key,clip);
    }
    add(key,clip){const v=this.host.video('gait-'+key);v.src=clip.url;v.gaitBaseRate=Number(clip.rate)||1;this.videos[key]=v;}
    queue(work){const task=this.pending.then(work);this.pending=task.catch(()=>{});return task;}
    setPhase(phase,direction=this.direction){
      this.phase=phase;this.direction=direction;
      Object.assign(this.host.state,{gaitPhase:phase,gaitDirection:direction,walking:['start','loop','stop'].includes(phase),
        walkDirection:['start','loop','stop'].includes(phase)?direction:null,motionReady:phase==='loop'});
      this.host.state.gaitHistory??=[];
      this.host.state.gaitHistory.push({phase,direction,at:performance.now()});
      if(this.host.state.gaitHistory.length>160)this.host.state.gaitHistory.shift();
    }
    async clip(key,phase,direction,loop=false){
      const v=this.videos[key];await this.host.seek(v,0);v.loop=loop;v.muted=true;v.playbackRate=Math.min(2.25,this.host.rate()*v.gaitBaseRate);
      if(!await this.host.show(v,phase==='turn'?'turn':'idle'))throw Error('Gait clip cannot play: '+key);
      this.current=v;this.setPhase(phase,direction);return v;
    }
    async ended(v){
      const until=performance.now()+Math.max(1,(v.duration-v.currentTime)/v.playbackRate)*1000+8000;
      while(!v.ended&&v.currentTime<v.duration-.025){
        if(this.host.stopped())throw Error('Stage disconnected');
        if(performance.now()>until)throw Error('Gait playback stalled');
        await new Promise(r=>setTimeout(r,12));
      }
      v.pause();
    }
    async settleNow(){
      if(this.phase==='loop'){
        // Let the current stride finish. Stop begins at this exact gait phase.
        this.current.loop=false;await this.ended(this.current);
        const v=await this.clip(this.direction+'-stop','stop',this.direction);
        await this.ended(v);this.setPhase('stand');
      }
    }
    settle(){return this.queue(()=>this.settleNow());}
    face(to,valid=()=>true){return this.queue(async()=>{
      await this.settleNow();if(!valid())return false;
      for(const key of turnPath(this.host.state.heading,to)){
        if(!valid())return false;
        const [from,target]=key.split('-');
        Object.assign(this.host.state,{turning:true,turnFrom:from,turnTo:target});
        try{const v=await this.clip('turn-'+key,'turn',from);await this.ended(v);this.host.state.heading=target;this.setPhase('stand',target);}
        finally{this.host.state.turning=false;}
      }
      return valid();
    });}
    start(direction,valid=()=>true){return this.queue(async()=>{
      if(!valid())return false;
      if(this.phase==='loop'&&this.direction===direction)return true;
      const v=await this.clip(direction+'-start','start',direction);await this.ended(v);
      // Even an interrupted start lands in a complete gait before settling.
      await this.clip(direction+'-loop','loop',direction,true);
      if(!valid()){await this.settleNow();return false;}
      return true;
    });}
    motion(){
      if(!['start','loop','stop'].includes(this.phase)||this.host.active()!==this.current)return null;
      const t=this.current.currentTime/this.current.duration;
      return {direction:this.direction,gain:this.phase==='start'?smooth(t):this.phase==='stop'?1-smooth(t):1};
    }
    stoppingSeconds(){
      if(this.phase!=='loop')return 0;
      return Math.max(0,this.current.duration-this.current.currentTime)+this.pack.walks[this.direction].stop.duration*.5;
    }
  }
  const api={Player,turnPath,validate};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.WhaleGait=api;
})(typeof window!=='undefined'?window:globalThis);
