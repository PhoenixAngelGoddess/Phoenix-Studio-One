/* A single spring moves the existing silhouette: no cross-fade or duplicate pet. */
(function(root){
  class Lift {
    constructor(){this.held=false;this.lift=0;this.velocity=0;this.angle=0;this.spin=0;this.target=0;this.lastX=null;this.lastMove=0;this.phase=0;}
    begin(x,now){this.held=true;this.lastX=x;this.lastMove=now;this.target=0;}
    move(x,now){const dt=Math.max(16,now-this.lastMove);this.target=Math.max(-7,Math.min(7,-(x-this.lastX)/dt*5));this.lastX=x;this.lastMove=now;}
    end(){this.held=false;this.target=0;this.lastX=null;}
    step(dt,now,reduced=false){
      dt=Math.min(.034,Math.max(0,dt));this.phase+=dt;
      if(now-this.lastMove>100)this.target*=Math.exp(-dt*8);
      const target=this.held?1:0,angle=this.held?(this.target+(reduced?0:Math.sin(this.phase*3.2)*1.1)):0;
      this.velocity+=((target-this.lift)*160-this.velocity*22)*dt;this.lift+=this.velocity*dt;
      this.spin+=((angle-this.angle)*100-this.spin*18)*dt;this.angle+=this.spin*dt;
      if(!this.held&&Math.abs(this.lift)<.001&&Math.abs(this.velocity)<.01){this.lift=0;this.velocity=0;}
      return {lift:this.lift,angle:reduced?0:this.angle,stretch:reduced?1:1+this.lift*.025,shadow:1-this.lift*.28};
    }
    get active(){return this.held||Math.abs(this.lift)>.002;}
  }
  root.WhaleLift=Lift;if(typeof module!=='undefined')module.exports=Lift;
})(typeof window==='undefined'?globalThis:window);
