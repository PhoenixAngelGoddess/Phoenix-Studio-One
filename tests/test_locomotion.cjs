const test=require('node:test');
const assert=require('node:assert/strict');
const {targetAt,advance,mediaStep}=require('../web/locomotion.js');

test('a complete patrol uses four matching directions without diagonal steps',()=>{
  const seen=new Set();let position={x:.54,y:0},previous=null;
  for(let i=0;i<120*60;i++){
    const target=targetAt(i/60,.54,.18,.8,.15,.85);
    const next=advance(position,target,{width:1280,height:720,low:.15,high:.85,anchor:.54,speed:.8,dt:1/60,enabled:true,busy:false,previous});
    assert(next.x>=.15&&next.x<=.85&&next.y>=0&&next.y<=.1);
    const dx=next.x-position.x,dy=next.y-position.y;
    assert(!(Math.abs(dx)>0&&Math.abs(dy)>0),'turns must not jitter diagonally');
    if(next.moving){
      seen.add(next.direction);previous=next.direction;
      if(next.direction==='left')assert(dx<0&&dy===0);
      if(next.direction==='right')assert(dx>0&&dy===0);
      if(next.direction==='up')assert(dy>0&&dx===0);
      if(next.direction==='down')assert(dy<0&&dx===0);
    }
    position=next;
  }
  assert.deepEqual([...seen].sort(),['down','left','right','up']);
});

test('speech freezes depth and position; disabling roaming parks at the current position',()=>{
  const options={width:1280,height:720,low:.15,high:.85,anchor:.54,speed:.8,dt:.1,enabled:true,busy:true,previous:'up'};
  const start={x:.3,y:.06},target={x:.8,y:0};
  const paused=advance(start,target,options);
  assert.deepEqual(paused,{...start,direction:null,moving:false});
  const resumed=advance(start,target,{...options,busy:false});
  assert(resumed.moving&&resumed.x>start.x);
  assert.deepEqual(advance(start,target,{...options,enabled:false}),{...start,direction:null,moving:false});
});

test('narrow portrait stages clamp footsteps, even after a long frame',()=>{
  const next=advance({x:.59,y:.099},{x:4,y:4},{width:390,height:844,low:.4,high:.6,anchor:.5,speed:1.8,dt:15,enabled:true,busy:false});
  assert(next.x<=.6&&next.y<=.1);
  assert(Math.abs(next.x-.59)<=.045*1.8*.1+1e-10);
});

test('translation follows played media and stops on paused or stalled frames',()=>{
  const previous={id:'left',time:.5},sample={id:'left',time:.52,duration:2,paused:false,ready:true,rate:1};
  assert(Math.abs(mediaStep(previous,sample,.02).seconds-.02)<1e-9);
  assert.equal(mediaStep(previous,{...sample,paused:true},.02).seconds,0);
  assert.equal(mediaStep(previous,{...sample,time:.5},.02).seconds,0);
  assert.equal(mediaStep(previous,{...sample,ready:false},.02).seconds,0);
  assert(Math.abs(mediaStep(previous,{...sample,time:.54,rate:2},.02).seconds-.04)<1e-9);
});

test('a normal loop advances distance but clip switches and seeks never teleport',()=>{
  const sample={id:'up',time:.01,duration:1,paused:false,ready:true,rate:1};
  assert(Math.abs(mediaStep({id:'up',time:.99},sample,.02).seconds-.02)<1e-9);
  assert.equal(mediaStep({id:'down',time:.99},sample,.02).seconds,0);
  assert.equal(mediaStep({id:'up',time:.5},{...sample,time:.1},.02).seconds,0);
  assert.equal(mediaStep({id:'up',time:.1},{...sample,time:.8},.02).seconds,0);
});
