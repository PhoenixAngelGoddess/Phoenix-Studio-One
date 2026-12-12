const assert=require('node:assert/strict');
const {Player,validate}=require('../web/grab-player.js');
const pack={version:1,pickup:{url:'/static/stage-media/grab-v1/pickup.webm',duration:1},hold:{url:'/static/stage-media/grab-v1/hold.webm',duration:2},land:{url:'/static/stage-media/grab-v1/land.webm',duration:1},exits:[1,2]};
const flush=()=>new Promise(r=>setImmediate(r));
function make(ready=async()=>{},manifest=pack){
 const shown=[],hooks={video(){return {dataset:{},currentTime:0,ended:false,paused:false,classList:{toggle(){},remove(){}},addEventListener(){},pause(){this.paused=true;}};},ready,visible:(on,phase)=>shown.push([on,phase]),landing(){},relift(){},done(){},failed(){}};
 return {p:new Player(manifest,hooks),shown};
}
(async()=>{
 assert.throws(()=>validate({...pack,hold:{url:'https://external/video',duration:2}}));
 let {p,shown}=make();p.hold();await flush();assert.equal(p.phase,'pickup');
 p.clips.pickup.currentTime=1;p.tick();await flush();assert.equal(p.phase,'hold');
 p.clips.hold.currentTime=.25;p.release();p.tick();assert.equal(p.phase,'hold');
 p.clips.hold.currentTime=1;p.tick();await flush();assert.equal(p.phase,'land');
 p.hold();assert.equal(p.phase,'land');p.clips.land.currentTime=1;p.tick();await flush();assert.equal(p.phase,'pickup');
 p.release();p.clips.pickup.currentTime=1;p.tick();await flush();assert.equal(p.phase,'land');
 p.clips.land.currentTime=1;p.tick();await flush();assert.equal(p.active,false);assert.deepEqual(shown.at(-1),[false,'idle']);
 let finishReady;({p,shown}=make(()=>new Promise(r=>finishReady=r)));p.hold();p.cancel();finishReady();await flush();assert.equal(p.active,false);assert(!shown.some(([on])=>on));
 ({p}=make());p.hold();await flush();p.clips.pickup.currentTime=1;p.tick();await flush();p.clips.hold.currentTime=1.99;p.previous=1.99;p.release();p.clips.hold.currentTime=.02;p.tick();await flush();assert.equal(p.phase,'land');
 const variants={...pack,exits:[.33,.66,1,1.33,1.66,2],landings:Array(6).fill(pack.land),quickLanding:pack.land};
 ({p}=make(async()=>{},variants));p.hold();await flush();p.clips.pickup.currentTime=1;p.tick();await flush();
 p.clips.hold.currentTime=.7;p.release();assert.equal(p.exitAt,1);assert.equal(p.landingKey,'exit2');
 p.clips.hold.currentTime=1;p.tick();await flush();assert.equal(p.currentKey,'exit2');
 p.clips.exit2.currentTime=1;p.tick();await flush();assert.equal(p.active,false);
 assert.throws(()=>validate({...variants,landings:[]}));
 // Stay on the final opaque frame until the matching idle frame is decoded.
 let restoreReady;({p,shown}=make());p.hooks.restore=()=>new Promise(r=>restoreReady=r);
 p.hold();await flush();p.release();p.clips.pickup.currentTime=1;p.tick();await flush();
 p.clips.land.currentTime=1;p.tick();assert.equal(p.active,true);assert.equal(p.busy,true);
 assert(!shown.some(([on])=>!on));p.hold();restoreReady();await flush();assert.equal(p.phase,'pickup');
 // A late restore cannot resurrect playback after cancellation.
 p.release();p.clips.pickup.currentTime=1;p.tick();await flush();p.clips.land.currentTime=1;p.tick();
 p.cancel();restoreReady();await flush();assert.equal(p.active,false);
 console.log('Grab playback: pickup, seam release, re-grab during landing, fast release, cancellation and loop wrap passed.');
})().catch(e=>{console.error(e);process.exitCode=1;});
