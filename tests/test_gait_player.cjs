const test=require('node:test'),assert=require('node:assert/strict');
const {Player,turnPath,validate}=require('../web/gait-player.js');
const headings=['down','left','up','right'];
function pack(){
  const p={version:1,walks:{},turns:{}};
  for(const d of headings){p.walks[d]={};for(const phase of ['start','loop','stop'])p.walks[d][phase]={url:d+'-'+phase,duration:.06};
    for(const target of headings)for(const edge of turnPath(d,target))p.turns[edge]={url:edge,duration:.06};}
  return p;
}
test('every facing change resolves to adjacent authored clips without reversing frames',()=>{
  for(const from of headings)for(const to of headings){
    const path=turnPath(from,to);assert(path.length<=2);let at=from;
    for(const edge of path){const [a,b]=edge.split('-');assert.equal(a,at);assert.notEqual(a,b);at=b;}
    assert.equal(at,to);
  }
});
test('incomplete media cannot enable the new movement system',()=>{
  const p=pack();delete p.walks.up.stop;assert.throws(()=>validate(p),/Missing up stop/);
  const t=pack();delete t.turns['down-left'];assert.throws(()=>validate(t),/Missing turn/);
});
function fixture(){
  let active;const videos=[],state={heading:'down'};
  const host={state,video(id){const v={id,duration:.06,currentTime:0,ended:false,playing:false,loop:false,playbackRate:1,pause(){this.playing=false}};videos.push(v);return v},
    seek:async v=>{v.currentTime=0;v.ended=false;v.playing=false},show:async v=>{active=v;v.playing=true;return true},rate:()=>1,active:()=>active,stopped:()=>false};
  const timer=setInterval(()=>{for(const v of videos)if(v.playing){v.currentTime+=.02;if(v.currentTime>=v.duration){if(v.loop)v.currentTime=0;else{v.currentTime=v.duration;v.ended=true;v.playing=false}}}},2);
  return {player:new Player(pack(),host),state,close:()=>clearInterval(timer)};
}
test('stop waits for the current stride, and settles before a direction change',async()=>{
  const f=fixture();try{
    await f.player.start('down');assert.equal(f.player.phase,'loop');
    await f.player.face('up');assert.equal(f.state.heading,'up');assert.equal(f.player.phase,'stand');
    assert.deepEqual(f.state.gaitHistory.map(x=>x.phase),['start','loop','stop','stand','turn','stand','turn','stand']);
    assert.equal(f.player.motion(),null);
  }finally{f.close()}
});
test('an interaction arriving during start cannot leave a raised-foot freeze or a stale walk',async()=>{
  const f=fixture();let valid=true;try{
    const starting=f.player.start('down',()=>valid);setTimeout(()=>valid=false,3);
    const facing=f.player.face('left');
    assert.equal(await starting,false);assert.equal(await facing,true);
    assert.equal(f.player.phase,'stand');assert.equal(f.state.heading,'left');
    assert.equal(f.state.walking,false);assert.equal(f.state.walkDirection,null);
  }finally{f.close()}
});
