/* Deliberate, sustained reversals trigger dizziness; holding and jitter do not. */
(function(root){
  class Shake {
    constructor(){this.cancel();}
    cancel(){this.held=false;this.dizzy=false;this.started=0;this.recoverUntil=0;this.point=null;this.direction=null;this.leg=0;this.turns=[];this.lastMove=0;}
    begin(x,y,now){this.held=true;this.recoverUntil=0;this.point={x,y};this.direction=null;this.leg=0;this.turns=[];this.lastMove=now;}
    trigger(now){if(!this.dizzy){this.dizzy=true;this.started=now;}}
    move(x,y,now){
      if(!this.held||!this.point)return;
      const dx=x-this.point.x,dy=y-this.point.y,d=Math.hypot(dx,dy);
      if(d<.012)return;
      if(now-this.lastMove>650){this.turns=[];this.direction=null;this.leg=0;}
      this.lastMove=now;this.point={x,y};const dir={x:dx/d,y:dy/d};
      if(this.direction&&dir.x*this.direction.x+dir.y*this.direction.y<-.4){
        if(this.leg>=.035)this.turns.push({time:now,distance:this.leg});
        this.leg=0;
      }
      this.leg+=d;this.direction=dir;this.turns=this.turns.filter(t=>now-t.time<=2200);
      if(this.turns.length>=3&&now-this.turns[0].time>=600&&this.turns.reduce((n,t)=>n+t.distance,0)>=.28)this.trigger(now);
    }
    release(){const was=this.held;this.held=false;return was;}
    landed(now){if(this.dizzy&&!this.held&&!this.recoverUntil)this.recoverUntil=now+1400;}
    step(now){
      if(this.recoverUntil&&now>=this.recoverUntil){this.cancel();return 0;}
      if(!this.dizzy)return 0;
      return Math.min(1,Math.max(0,(now-this.started)/180),this.recoverUntil?Math.max(0,(this.recoverUntil-now)/700):1);
    }
    get active(){return this.dizzy;}
  }
  function components(pixels,w,h,test){
    const mask=new Uint8Array(w*h),queue=new Int32Array(w*h),result=[];
    for(let i=0;i<mask.length;i++){const k=i*4;mask[i]=test(pixels[k],pixels[k+1],pixels[k+2],pixels[k+3],i%w,Math.floor(i/w))?1:0;}
    for(let i=0;i<mask.length;i++){
      if(!mask[i])continue;let head=0,tail=1,minX=w,maxX=0,minY=h,maxY=0,sx=0,sy=0;queue[0]=i;mask[i]=0;
      while(head<tail){const n=queue[head++],x=n%w,y=Math.floor(n/w);sx+=x;sy+=y;minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
        for(const next of [x>0?n-1:-1,x<w-1?n+1:-1,y>0?n-w:-1,y<h-1?n+w:-1])if(next>=0&&mask[next]){mask[next]=0;queue[tail++]=next;}
      }
      result.push({x:minX,y:minY,w:maxX-minX+1,h:maxY-minY+1,area:tail,cx:sx/tail,cy:sy/tail});
    }return result;
  }
  function eyesInFrame(pixels,w,h){
    const faces=components(pixels,w,h,(r,g,b,a)=>a>220&&r>165&&g>105&&b>90&&r-g>12&&r-b>8)
      .filter(c=>c.area>250&&c.w>35&&c.h>35&&c.w/c.h>.6&&c.w/c.h<1.8).sort((a,b)=>b.area-a.area);
    const face=faces[0];if(!face)return null;
    const candidates=components(pixels,w,h,(r,g,b,a,x,y)=>a>220&&b>r*1.2&&g>70&&b>g*.95&&x>face.x+face.w*.1&&x<face.x+face.w*.9&&y>face.y+face.h*.2&&y<face.y+face.h*.72)
      .filter(c=>c.area>=12&&c.w>=face.w*.06&&c.w<face.w*.3&&c.h<face.h*.28);
    const eye=side=>candidates.filter(c=>side*(c.cx-face.cx)>face.w*.1).sort((a,b)=>b.area-a.area)[0];
    const left=eye(-1),right=eye(1);
    const pair=left&&right&&Math.abs(left.cy-right.cy)<face.h*.2?[left,right].map(c=>({x:(c.cx-face.x)/face.w,y:(c.cy-c.h*.35-face.y)/face.h,rx:c.w*.64/face.w,ry:c.h*.88/face.h})):null;
    return {face,pair};
  }
  // Draw one live video into non-overlapping bands. A smooth rotation field
  // moves the head/shoulders, while the feet stay planted. No duplicate layer.
  class View {
    constructor(actor){
      this.actor=actor;this.canvas=document.createElement('canvas');this.canvas.id='petDizzy';this.canvas.setAttribute('aria-hidden','true');
      this.canvas.width=854;this.canvas.height=640;actor.append(this.canvas);this.ctx=this.canvas.getContext('2d');
      this.buffer=document.createElement('canvas');this.buffer.width=854;this.buffer.height=640;this.bctx=this.buffer.getContext('2d');
      this.stars=document.createElement('span');this.stars.className='pet-dizzy-stars';this.stars.setAttribute('aria-hidden','true');
      this.stars.innerHTML='<i>✦</i><i>✧</i><i>✦</i>';actor.append(this.stars);this.last=0;this.eyePair=null;this.eyeSource=null;
    }
    drawEyes(source,w,h,phase,gain,reduced){
      if(this.eyeSource!==source){this.eyeSource=source;this.eyePair=null;}
      const x0=Math.floor(w*.28),y0=Math.floor(h*.1),rw=Math.ceil(w*.44),rh=Math.ceil(h*.32);
      const found=eyesInFrame(this.bctx.getImageData(x0,y0,rw,rh).data,rw,rh);
      if(!found){this.actor.dataset.dizzyEyes='0';return;}
      if(found.pair)this.eyePair=found.pair;
      if(!this.eyePair){this.actor.dataset.dizzyEyes='0';return;}
      const f=found.face;this.actor.dataset.dizzyEyes='2';
      for(const [i,eye]of this.eyePair.entries()){
        const x=x0+f.x+eye.x*f.w,y=y0+f.y+eye.y*f.h,rx=eye.rx*f.w,ry=eye.ry*f.h;
        this.bctx.save();this.bctx.globalAlpha=gain;this.bctx.translate(x,y);
        this.bctx.beginPath();this.bctx.ellipse(0,0,rx,ry,0,0,Math.PI*2);this.bctx.fillStyle='#f2edf8';this.bctx.fill();
        this.bctx.strokeStyle='#3d355c';this.bctx.lineWidth=1.4;this.bctx.stroke();this.bctx.clip();
        this.bctx.scale(rx,ry);this.bctx.rotate(reduced?0:phase*5*(i?-1:1));this.bctx.beginPath();
        for(let n=0;n<=100;n++){const t=n/100,a=t*Math.PI*4.4,r=.05+t*.78,x=Math.cos(a)*r,y=Math.sin(a)*r;if(!n)this.bctx.moveTo(x,y);else this.bctx.lineTo(x,y);}
        this.bctx.lineWidth=2.2/Math.max(rx,ry);this.bctx.lineCap='round';this.bctx.stroke();this.bctx.restore();
      }
    }
    render(shake,source,now,reduced=false){
      const gain=shake.step(now);this.actor.classList.toggle('pet-dizzy',shake.active);
      this.actor.dataset.petMessage=shake.active?(shake.held?'被摇晕啦…':'晕乎乎…让我站稳～'):'被抓住啦';
      this.actor.dataset.dizzyPhase=shake.active?(shake.held?'held':shake.recoverUntil?'recover':'landing'):'clear';
      if(!shake.active||!source||source.readyState<2){this.actor.classList.remove('pet-dizzy-render');this.actor.dataset.dizzyEyes='0';this.eyePair=null;return;}
      if(now-this.last<30)return;this.last=now;
      const w=Math.round(640*this.actor.offsetWidth/Math.max(1,this.actor.offsetHeight)),h=640;
      if(this.canvas.width!==w){this.canvas.width=w;this.buffer.width=w;}
      const ratio=Math.min(w/source.videoWidth,h/source.videoHeight),dw=source.videoWidth*ratio,dh=source.videoHeight*ratio;
      this.bctx.clearRect(0,0,w,h);this.bctx.drawImage(source,(w-dw)/2,(h-dh)/2,dw,dh);this.ctx.clearRect(0,0,w,h);
      const phase=(now-shake.started)/1000,angle=reduced?0:Math.sin(phase*9)*.05*gain,bob=reduced?0:Math.sin(phase*7)*2*gain;
      this.drawEyes(source,w,h,phase,gain,reduced);
      for(let y=0;y<h;y+=4){
        let t=Math.max(0,Math.min(1,(y/h-.34)/.24));const weight=1-t*t*(3-2*t);
        this.ctx.save();this.ctx.beginPath();this.ctx.rect(0,y,w,Math.min(4,h-y));this.ctx.clip();
        this.ctx.translate(w*.5,h*.42+bob*weight);this.ctx.rotate(angle*weight);this.ctx.translate(-w*.5,-h*.42);
        this.ctx.drawImage(this.buffer,0,0);this.ctx.restore();
      }
      this.actor.classList.add('pet-dizzy-render');
    }
  }
  root.WhaleDizzy={Shake,View};if(typeof module!=='undefined')module.exports={Shake,eyesInFrame};
})(typeof window==='undefined'?globalThis:window);
