/* Authored pickup, dangling loop and soft landing. Never blend silhouettes. */
(function(root){
  function validate(pack){
    if(pack?.version!==1)throw Error('抓放动作版本无效');
    for(const c of [pack.pickup,pack.hold,pack.land,...(pack.landings||[]),...(pack.quickLanding?[pack.quickLanding]:[])]){
      if(!c||!/^\/static\/stage-media\/grab-v[12]\/[a-z-]+\.webm$/.test(c.url)||!Number.isFinite(c.duration)||c.duration<=0||c.duration>12)throw Error('抓放动作片段无效');
    }
    if(!Array.isArray(pack.exits)||pack.exits.some(x=>!Number.isFinite(x)||x<0||x>pack.hold.duration))throw Error('抓放衔接点无效');
    if(pack.landings&&pack.landings.length!==pack.exits.length)throw Error('落地片段数量无效');
    if(pack.exits.some((x,i)=>i&&x<=pack.exits[i-1]))throw Error('抓放衔接点顺序无效');
    return pack;
  }
  class Player {
    constructor(pack,hooks){
      this.pack=validate(pack);this.hooks=hooks;this.phase='idle';this.wanted=false;this.active=false;this.busy=false;this.ticket=0;this.exitAt=null;this.previous=0;
      this.entries={pickup:pack.pickup,hold:pack.hold,land:pack.land};
      (pack.landings||[]).forEach((c,i)=>this.entries['exit'+i]=c);
      if(pack.quickLanding)this.entries.quick=pack.quickLanding;
      this.landingKey=pack.quickLanding?'quick':'land';this.currentKey='pickup';
      this.clips={};for(const [phase,entry] of Object.entries(this.entries)){
        const v=hooks.video('grab-'+phase);v.dataset.grabPose='1';v.src=entry.url;v.muted=true;v.loop=phase==='hold';
        v.addEventListener('ended',()=>{if(this.currentKey===phase&&!this.busy)this.advance();});
        v.addEventListener('error',()=>{if(this.active)this.fail();});this.clips[phase]=v;
      }
    }
    hold(){this.wanted=true;this.exitAt=null;if(!this.active&&!this.busy)this.enter('pickup');}
    release(){if(!this.wanted)return;this.wanted=false;if(this.phase==='hold'&&!this.busy)this.planExit();}
    planExit(){const t=this.clips.hold.currentTime;let i=this.pack.exits.findIndex(x=>x>=t+.025);if(i<0)i=this.pack.exits.length-1;this.exitAt=this.pack.exits[i]??this.pack.hold.duration;this.landingKey=this.pack.landings?'exit'+i:'land';}
    async enter(phase){
      const ticket=++this.ticket;this.busy=true;this.active=true;this.phase=phase;this.exitAt=null;
      try{
        this.clips[this.currentKey]?.pause();
        const key=phase==='land'?this.landingKey:phase;this.currentKey=key;
        const v=this.clips[key];v.pause();v.currentTime=0;
        await this.hooks.ready(v);
        if(ticket!==this.ticket){if(!this.active||this.phase!==phase)v.pause();return;}
        for(const [name,clip]of Object.entries(this.clips)){clip.classList.toggle('grab-visible',name===key);if(name!==key)clip.pause();}
        this.hooks.visible(true,phase);this.previous=0;
        if(phase==='land')this.hooks.landing();
        this.busy=false;if(phase==='hold'&&!this.wanted)this.planExit();
      }catch{if(ticket===this.ticket)this.fail();}
    }
    advance(){
      if(this.phase==='pickup'){this.landingKey=this.pack.quickLanding?'quick':'land';this.enter(this.wanted?'hold':'land');}
      else if(this.phase==='hold')this.enter(this.wanted?'hold':'land');
      else if(this.phase==='land')this.restore();
    }
    async restore(){
      const ticket=++this.ticket;this.busy=true;this.clips[this.currentKey].pause();
      try{await this.hooks.restore?.();}catch{if(ticket===this.ticket)this.fail();return;}
      if(ticket!==this.ticket)return;
      this.busy=false;
      if(this.wanted){this.hooks.relift();this.enter('pickup');}
      else this.finish();
    }
    tick(){
      if(!this.active||this.busy)return;
      const v=this.clips[this.currentKey],duration=this.entries[this.currentKey].duration;
      if(this.phase==='hold'){
        if(!this.wanted&&this.exitAt===null)this.planExit();
        if(!this.wanted&&(v.currentTime>=this.exitAt||v.currentTime+.05<this.previous)){this.enter('land');return;}
      }else if(v.ended||v.currentTime>=duration-.025){this.advance();return;}
      this.previous=v.currentTime;
    }
    finish(){++this.ticket;this.active=false;this.busy=false;this.phase='idle';for(const v of Object.values(this.clips)){v.pause();v.classList.remove('grab-visible');}this.hooks.visible(false,'idle');this.hooks.done();}
    fail(){this.wanted=false;this.finish();this.hooks.failed();}
    cancel(){this.wanted=false;this.finish();}
  }
  root.WhaleGrab={Player,validate};if(typeof module!=='undefined')module.exports={Player,validate};
})(typeof window==='undefined'?globalThis:window);
