const assert=require('node:assert/strict');
const Lift=require('../web/pet-drag.js');
const pet=new Lift();pet.begin(0,0);
for(let i=1;i<=120;i++){pet.move(i*20,i*16);const s=pet.step(.016,i*16);assert(Number.isFinite(s.angle));assert(Math.abs(s.angle)<9);assert(s.lift>=0&&s.lift<1.04);}
assert(pet.lift>.98);pet.end();
for(let i=121;i<360;i++)pet.step(.016,i*16);
assert.equal(pet.active,false);assert.equal(pet.lift,0);assert(Math.abs(pet.angle)<.001);
pet.begin(40,6000);pet.move(100,6016);assert.equal(pet.step(.016,6016,true).angle,0);
pet.end();pet.begin(100,6020);pet.step(10,6020);assert(Number.isFinite(pet.lift));
console.log('Lift: bounded swing, release settling, reduced motion, rapid re-grab passed.');
