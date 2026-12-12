const assert=require('node:assert/strict');
const {Shake,eyesInFrame}=require('../web/pet-dizzy.js');
assert.equal(eyesInFrame(new Uint8Array(200*200*4),200,200),null,'transparent image has no face');
const skin=new Uint8Array(200*200*4);for(let y=50;y<120;y++)for(let x=50;x<130;x++)skin.set([240,180,165,255],(y*200+x)*4);
assert.equal(eyesInFrame(skin,200,200).pair,null,'a skin patch alone must not invent eyes');
function wave(s,from,to,vertical=false){for(let t=from;t<=to;t+=16){const offset=.12*Math.sin((t-from)/300*Math.PI);s.move(vertical?.5:.5+offset,vertical?.2+offset:.2,t);s.step(t);}}
let s=new Shake();s.begin(.5,.2,0);
for(let t=0;t<15000;t+=100)s.move(.5,.2,t);assert(!s.active,'holding still');
for(let t=15000;t<20000;t+=16)s.move(.5+Math.sin(t)*.002,.2,t);assert(!s.active,'pointer jitter');
s=new Shake();s.begin(0,.2,0);for(let t=0;t<4000;t+=16)s.move(t/4000,.2,t);assert(!s.active,'one-way drag');
s=new Shake();s.begin(.5,.2,0);wave(s,0,550);assert(!s.active,'short shake');
wave(s,1500,2050);assert(!s.active,'pause resets the streak');
s=new Shake();s.begin(.5,.2,0);wave(s,0,1400);assert(s.active,'quicker trigger within 1.4 seconds');
s=new Shake();s.begin(.5,.2,0);wave(s,0,3400);assert(s.active,'sustained reversals');
s.release();s.step(3800);assert(s.active,'wait for landing');s.landed(4000);assert(s.recoverUntil===5400);s.step(5000);assert(s.active);s.step(5401);assert(!s.active,'recover completely');
s=new Shake();s.begin(.5,.2,0);wave(s,0,3400,true);assert(s.active,'vertical shaking');
s.release();s.landed(3500);s.begin(.5,.2,3600);s.step(6000);assert(s.active&&s.held,'re-grab cancels recovery');s.cancel();assert(!s.active);
console.log('Dizziness: no stationary/jitter/one-way trigger; sustained horizontal/vertical shake, pause reset, landing recovery and re-grab passed.');
