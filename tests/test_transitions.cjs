const test=require('node:test');
const assert=require('node:assert/strict');
const {planTurn,gaitSettle,turnTravel}=require('../web/transitions.js');

test('all heading changes use a continuous shortest turn inside the double-cycle video',()=>{
  const headings=['down','left','up','right'];
  for(const from of headings)for(const to of headings){
    const plan=planTurn(from,to);
    if(from===to){assert.equal(plan,null);continue;}
    assert(plan.duration>0&&plan.duration<=3);
    assert(plan.start>=0&&plan.end<=12);
  }
  assert.equal(planTurn('left','down').reverse,true);
  assert.equal(planTurn('down','left').reverse,false);
  assert.equal(planTurn('up','down').duration,2.75);
});

test('settling waits for the next planted step without waiting an entire loop',()=>{
  for(const time of [0,.1,.49,4.92,10]){
    const wait=gaitSettle(time);
    assert(wait>=.045&&wait<=.16);
  }
});

test('a linked walking turn travels continuously toward its destination',()=>{
  let position={x:.54,y:0};
  const target={x:.44,y:.08};let travelled=false;
  for(let n=0;n<60;n++){
    const next=turnTravel(position,target,'left','up',n/59,1/60,.8,false,{low:.2,high:.8});
    assert(next.x<=position.x&&next.y>=position.y);
    assert(next.x>=target.x&&next.y<=target.y);
    assert(Math.abs(next.x-position.x)<.001&&Math.abs(next.y-position.y)<.001);
    travelled ||= next.x!==position.x||next.y!==position.y;
    position=next;
  }
  assert(travelled);
});

test('short routes retain distance for real walking after a long turn',()=>{
  const origin={x:.5,y:0},target={x:.52,y:.04};let position={...origin};
  for(let i=0;i<300;i++)position=turnTravel(position,target,'down','right',i/299,1/60,.8,true,{low:.2,high:.8,turnOrigin:origin});
  assert(position.x<=.505+1e-9&&position.y<=.01+1e-9);
  assert(position.x>origin.x||position.y>origin.y);
  assert(target.x-position.x>=.015-1e-9&&target.y-position.y>=.03-1e-9);
});
