/* Layout editing is local to operator previews. OBS receives only the artwork. */
window.WhaleRoom={create(hooks){
  const labels={brand:'直播间名牌',comment:'观众弹幕',caption:'回复气泡',music:'正在播放',request:'点歌提示',clock:'海底时钟',note:'心情留言牌',stars:'海星挂饰',bubbles:'珍珠泡泡'};
  const nodes={brand:document.querySelector('.brand'),comment:document.querySelector('#comment'),caption:document.querySelector('#caption')};
  const markup={music:'<div class="room-disc"></div><div class="room-song"><b>听你想听的歌</b><small>弹幕发送：点歌 歌名</small><div class="room-progress"><i></i></div></div>',request:'<b>一起听歌</b> <span></span>',clock:'',note:'',stars:'<svg class="room-svg" viewBox="0 0 150 190" aria-hidden="true"><path d="M75 0V38M28 0V90M125 0V100" stroke="#c9a466" stroke-width="2"/><path d="m75 25 13 30 33 3-25 22 7 33-28-17-29 17 8-33-26-22 34-3Z" fill="#efd39b" stroke="#fff1d4" stroke-width="3"/><path d="m28 91 8 18 20 2-15 13 4 20-17-10-17 10 4-20-15-13 20-2Z" fill="#a8d9dc"/><circle cx="125" cy="117" r="15" fill="#f4e5c6"/><circle cx="76" cy="146" r="7" fill="#d5ebef"/></svg>',bubbles:'<svg class="room-svg" viewBox="0 0 150 170" aria-hidden="true"><g fill="#d7f5ff35" stroke="#e1f8ffb8" stroke-width="2"><circle cx="80" cy="40" r="31"/><circle cx="35" cy="108" r="24"/><circle cx="111" cy="140" r="18"/><circle cx="124" cy="85" r="10"/></g><g fill="#ffffffc9"><circle cx="69" cy="27" r="5"/><circle cx="27" cy="99" r="4"/><circle cx="107" cy="134" r="3"/></g></svg>'};
  for(const [id,html]of Object.entries(markup)){const el=document.createElement('div');el.id='room'+id[0].toUpperCase()+id.slice(1);el.className='room-card';el.hidden=true;el.innerHTML=html;document.body.append(el);nodes[id]=el;}
  const notice=document.createElement('div');notice.id='roomSaveState';notice.setAttribute('role','status');document.body.append(notice);
  const interactive=new URLSearchParams(location.search).has('preview');
  if(interactive)document.body.classList.add('room-preview');
  let widgets={},editing=false,drag=null,chain=Promise.resolve(),noticeTimer,song=null,songStarted=0;
  const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
  function inform(text){notice.textContent=text;notice.classList.add('on');clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>notice.classList.remove('on'),2400);}
  function announce(type,extra={}){if(parent!==window)parent.postMessage({type,...extra},location.origin);}
  function persist(item,patch){
    inform('正在保存位置…');
    chain=chain.catch(()=>{}).then(async()=>{
      try{const r=await fetch('/api/stage/layout',{method:'POST',headers:{'Content-Type':'application/json','X-BVB':'1'},body:JSON.stringify({item,patch})});const data=await r.json();if(!r.ok||!data.ok)throw Error(data.error||'保存失败');hooks.applyStage(data.stage);announce('whale-layout-saved',{stage:data.stage});inform('位置已保存');}
      catch(e){inform('位置未保存，请重新拖动重试');announce('whale-layout-error',{error:e.message});}
    });
  }
  function position(id){const el=nodes[id],cfg=widgets[id];if(!cfg)return;el.hidden=cfg.enabled===false;el.dataset.theme=cfg.theme||'pearl';el.style.transform='scale('+(cfg.scale||1)+')';el.style.bottom='auto';
    el.style.left=(clamp(cfg.x,0,.98)*100)+'%';el.style.top=(clamp(cfg.y,0,.98)*100)+'%';
    const rect=el.getBoundingClientRect();if(rect.width){el.style.left=Math.max(0,Math.min(cfg.x*innerWidth,innerWidth-rect.width-3))+'px';el.style.top=Math.max(0,Math.min(cfg.y*innerHeight,innerHeight-rect.height-3))+'px';}
    if(id==='note')el.textContent=cfg.text||'把今天的烦恼留在岸上';if(id==='request')el.querySelector('span').textContent=cfg.text||'弹幕发送：点歌 歌名';
  }
  function apply(cfg){widgets=structuredClone(cfg.widgets||{});for(const id of Object.keys(nodes))if(drag?.id!==id)position(id);}
  function select(id){for(const [key,el]of Object.entries(nodes))el.classList.toggle('selected',key===id);announce('whale-layout-select',{item:id});}
  function editingMode(value){const next=interactive&&!!value;if(next!==editing){editing=next;hooks.editingChanged?.(editing);}document.body.classList.toggle('room-editing',editing);for(const el of Object.values(nodes)){el.tabIndex=editing?0:-1;}}
  function move(id,dx,dy,start){
    if(id==='actor'){hooks.actorMove({x:clamp(start.x+dx/innerWidth,.05,.95),y:clamp(start.y-dy/innerHeight,0,.75)});return;}
    const el=nodes[id],r=el.getBoundingClientRect();widgets[id]={...widgets[id],x:clamp(start.x+dx/innerWidth,0,Math.max(0,1-r.width/innerWidth-.004)),y:clamp(start.y+dy/innerHeight,0,Math.max(0,1-r.height/innerHeight-.004))};position(id);
  }
  function saveMove(id){if(id==='actor'){hooks.actorEnd();const p=hooks.actorPosition();persist('actor',{actor_x:p.x,actor_y:p.y,roam_enabled:false});}else persist(id,{x:widgets[id].x,y:widgets[id].y});}
  function bind(el,id){
    el.addEventListener('pointerdown',e=>{if(drag||!interactive||e.button!==0||(id!=='actor'&&!editing)||el.classList.contains('fullscreen'))return;if(id!=='actor'&&!widgets[id])return;
      drag={id,pointer:e.pointerId,sx:e.clientX,sy:e.clientY,start:id==='actor'?hooks.actorPosition():{x:el.getBoundingClientRect().left/innerWidth,y:el.getBoundingClientRect().top/innerHeight},moved:false};if(id==='actor'){hooks.actorStart();drag.moved=true;}el.setPointerCapture(e.pointerId);e.preventDefault();e.stopPropagation();if(id!=='actor')select(id);
    });
    el.addEventListener('pointermove',e=>{if(!drag||drag.pointer!==e.pointerId)return;const dx=e.clientX-drag.sx,dy=e.clientY-drag.sy;if(!drag.moved&&Math.hypot(dx,dy)<4)return;if(!drag.moved){drag.moved=true;if(id==='actor')hooks.actorStart();document.body.classList.add('room-dragging');}move(id,dx,dy,drag.start);});
    const finish=e=>{if(!drag||drag.pointer!==e.pointerId)return;const done=drag.moved;drag=null;document.body.classList.remove('room-dragging');if(done)saveMove(id);};
    addEventListener('blur',()=>{if(drag?.id===id)finish({pointerId:drag.pointer});});
    el.addEventListener('pointerup',finish);el.addEventListener('pointercancel',finish);el.addEventListener('lostpointercapture',finish);
    el.addEventListener('keydown',e=>{if(!interactive||(id!=='actor'&&!editing)||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();const step=e.shiftKey?20:5,start=id==='actor'?hooks.actorPosition():widgets[id];if(id==='actor')hooks.actorStart();move(id,e.key==='ArrowLeft'?-step:e.key==='ArrowRight'?step:0,e.key==='ArrowUp'?-step:e.key==='ArrowDown'?step:0,start);saveMove(id);});
  }
  for(const [id,el]of Object.entries(nodes)){el.dataset.roomWidget=id;el.setAttribute('aria-label',labels[id]);el.tabIndex=-1;bind(el,id);}
  hooks.actor.tabIndex=interactive?0:-1;hooks.actor.setAttribute('aria-label','拖动鲸鱼娘');bind(hooks.actor,'actor');
  addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==parent)return;const m=e.data;if(m?.type==='whale-layout-edit')editingMode(m.enabled);if(m?.type==='whale-layout-config')hooks.applyStage(m.stage);if(m?.type==='whale-layout-highlight')select(m.item);});
  addEventListener('resize',()=>{for(const id of Object.keys(nodes))position(id);});
  function music(value,elapsed=0){song=value||null;songStarted=performance.now()-elapsed*1000;const box=nodes.music;box.classList.toggle('playing',!!song);box.querySelector('b').textContent=song?.name||'听你想听的歌';box.querySelector('small').textContent=song?((song.artist||'网易云')+(song.requested_by?' · '+song.requested_by+' 点播':'')):'弹幕发送：点歌 歌名';box.querySelector('i').style.width='0';}
  setInterval(()=>{nodes.clock.textContent=new Date().toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'});if(song?.duration)nodes.music.querySelector('i').style.width=clamp((performance.now()-songStarted)/1000/song.duration*100,0,100)+'%';},1000);
  announce('whale-layout-ready');
  return {apply,music,editing:()=>editing};
}};
