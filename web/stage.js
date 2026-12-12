(() => {
'use strict';
const $=s=>document.querySelector(s),idle=$('#idleVideo'),talk=$('#talkVideo'),actor=$('#actor'),caption=$('#caption'),problem=$('#problem');
function video(id){const v=document.createElement('video');v.id=id;v.playsInline=true;v.preload='auto';v.muted=true;actor.append(v);return v;}
const custom=video('customVideo'),walk=video('walkVideo'),turnForward=video('turnVideo'),turnReverse=video('turnReverseVideo');
const directionWalks={};for(const direction of ['up','down','left','right'])directionWalks[direction]={video:video('walkVideo-'+direction),available:false};
const blend=document.createElement('canvas');blend.id='poseBlend';blend.width=1280;blend.height=1280;actor.append(blend);
const state=window.stageState={action:'idle',connected:false,ready:false,speaking:false,preparing:false,turning:false,transitioning:false,heading:'down',walking:false,walkDirection:null,motionReady:false,errors:[],live:{},lastDanmaku:'',lastReply:'',receivedCount:0,customId:null};
// Saved libraries can replace idle.src while the first play() is pending.
// That promise is then aborted even though the replacement starts normally.
// Observe actual playback so custom idle clips also unlock rehearsal controls.
idle.addEventListener('playing',()=>{if(!stopped&&active===idle)state.ready=true;});
let library=[],active=idle,sequence=0,intent=0,lastAlive=0,stopped=false,customRule=null,customTimer,speechTimer,captionTimer,commentTimer,musicActive=false,musicRule=null,stageConfig={},roamX=.54,roamY=0,lastRoamFrame=0,walkAvailable=false,locomotion='',lastDirection=null,poseTask=null,actionPending=false,restUntil=0,ws=null,stageInitialised=false,turnMotion=null,routeOffset=0,currentTarget=null,routeOrigin=null,mediaClock=null,resumeAfter=0;
const simulator=new URLSearchParams(location.search).has('simulator');
let simulatorTarget=null,simulatorBusy=false,simulatorEventId=null,simulatorAudioDone=null;
const preview=simulator||new URLSearchParams(location.search).has('preview'),delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let gait=null,gaitLoading=false,gaitManifest='';
let actorDragging=false;
const petLift=new WhaleLift(),dragClient=crypto.randomUUID();let remoteDragging=false,lastDragSend=0,remoteDragAt=0;
const petShake=new WhaleDizzy.Shake(),dizzyView=new WhaleDizzy.View(actor);
let petPose=null;
function beginGrab(){
  petShake.begin(roamX,Number(stageConfig.actor_y)||0,performance.now());
  actor.classList.add('pet-held');
  if(petPose?.phase!=='land')petLift.begin(roamX*innerWidth,performance.now());
  if(!petPose)return;
  const begin=()=>{if(actorDragging||remoteDragging)petPose.hold();};
  if(state.heading!=='down'&&!state.speaking&&!customRule&&!musicActive)frontAction(begin);else begin();
}
function endGrab(){const released=petShake.release();actor.classList.remove('pet-held');if(petPose?.active)petPose.release();else{petLift.end();if(released)petShake.landed(performance.now());}}
async function loadGrab(){try{
  const r=await fetch('/static/stage-media/grab-v2/manifest.json');if(!r.ok)throw Error('抓放素材未就绪');
  petPose=new WhaleGrab.Player(await r.json(),{video,
    ready:async v=>{if(v.seeking)await Promise.race([new Promise(resolve=>v.addEventListener('seeked',resolve,{once:true})),delay(900)]);await frameReady(v);},
    visible:(on,phase)=>{actor.classList.toggle('pet-pose',on);actor.dataset.grabPhase=phase;state.grabPhase=phase;},
    landing:()=>petLift.end(),relift:()=>petLift.begin(roamX*innerWidth,performance.now()),
    restore:async()=>{
      if(state.speaking||state.preparing||customRule||musicActive)return;
      // The landing ends on this exact idle plate. Decode it behind the
      // opaque landing layer before revealing it, never cross-fade poses.
      await seek(idle,0);
      if(!state.speaking&&!state.preparing&&!customRule&&!musicActive)await baseImmediate('idle');
    },
    done:()=>{petLift.end();petShake.landed(performance.now());restUntil=performance.now()+250;},failed:()=>warn('抓放动作暂时无法播放，请刷新直播画面重试。')});
  if(actorDragging||remoteDragging)beginGrab();
}catch{state.grabUnavailable=true;}}
loadGrab();
function moveActor(pos){pos=actorBounds(pos);roamX=pos.x;stageConfig={...stageConfig,actor_x:pos.x,actor_y:pos.y,roam_enabled:false};actor.style.left=(pos.x*100)+'%';actor.style.bottom=(.5+stageConfig.actor_y*100)+'%';$('#floorShadow').style.bottom=(5.4+stageConfig.actor_y*100)+'%';}
function sendDrag(held,force=false){const now=performance.now();if(simulator||!ws||ws.readyState!==1||(!force&&now-lastDragSend<45))return;lastDragSend=now;ws.send(JSON.stringify({kind:'stage_drag',client:dragClient,held,dizzy:petShake.active,x:roamX,y:Number(stageConfig.actor_y)||0}));}
setInterval(()=>{if(actorDragging)sendDrag(true,true);},200);
function actorBounds(pos){const side=Math.min(.44,actor.offsetWidth*.24/innerWidth)+.01;return {x:Math.max(side,Math.min(1-side,pos.x)),y:Math.max(0,Math.min(Math.max(0,1-actor.offsetHeight*.85/innerHeight-.06),pos.y))};}
const room=WhaleRoom.create({actor,applyStage:configStage,
  editingChanged:on=>{if(on&&stageInitialised&&!state.speaking&&!musicActive&&!customRule)frontAction(()=>baseImmediate('idle'));},
  actorPosition:()=>({x:roamX,y:Number(stageConfig.actor_y)||0}),
  actorStart:()=>{actorDragging=true;beginGrab();sendDrag(true,true);},
  actorMove:pos=>{moveActor(pos);const now=performance.now();petLift.move(roamX*innerWidth,now);petShake.move(roamX,Number(stageConfig.actor_y)||0,now);sendDrag(true);},
  actorEnd:()=>{actorDragging=false;endGrab();stageConfig.roam_enabled=false;routeOrigin=null;routeOffset=0;restUntil=performance.now()+650;sendDrag(false,true);}
});
async function loadGait(url){
  if(!url||url===gaitManifest)return;gaitManifest=url;gaitLoading=true;
  try{const response=await fetch(url);if(!response.ok)throw Error('gait manifest unavailable');
    const pack=await response.json();gait=new WhaleGait.Player(pack,{video,show,seek,rate:motionPlaybackRate,active:()=>active,state,stopped:()=>stopped});
    state.gaitPack=pack.name||'v2';actor.classList.add('gait-pack');blend.width=1706;blend.height=1280;locomotion='';
  }catch(error){warn('新版步态加载失败，暂用原动作：'+error.message);}
  finally{gaitLoading=false;}
}
if(new URLSearchParams(location.search).has('clean'))document.body.classList.add('clean');
function text(value){clearTimeout(captionTimer);caption.textContent=value||'';caption.classList.toggle('on',!!value);}
function warn(message){state.errors.push(message);problem.textContent=message;problem.style.display='block';}
function configStage(cfg){
if(actorDragging||remoteDragging)cfg={...cfg,actor_x:stageConfig.actor_x,actor_y:stageConfig.actor_y,roam_enabled:false};
actor.style.setProperty('--actor-height',(Math.max(.25,Math.min(.98,Number(cfg.actor_height)||.92))*100)+'%');
const bounds=actorBounds({x:Number(cfg.actor_x)||.54,y:Number(cfg.actor_y)||0});cfg={...cfg,actor_x:bounds.x,actor_y:bounds.y};const x=bounds.x;
if(!actorDragging&&(!stageInitialised||cfg.actor_x!==stageConfig.actor_x)){roamX=x;routeOrigin=null;routeOffset=0;}
stageInitialised=true;stageConfig=cfg;$('#title').textContent=cfg.title||'鲸鱼娘的小客厅';
actor.style.left=(x*100)+'%';actor.style.bottom=(.5+(Number(cfg.actor_y)||0)*100)+'%';
$('#floorShadow').style.left=(x*100)+'%';$('#floorShadow').style.bottom=(5.4+(Number(cfg.actor_y)||0)*100)+'%';
actor.style.setProperty('--actor-height',(Math.max(.25,Math.min(.98,Number(cfg.actor_height)||.92))*100)+'%');room.apply(cfg);
for(const [v,url]of [[turnForward,cfg.turn_url||'/static/stage-media/turn-motion.webm'],[turnReverse,cfg.turn_reverse_url||'/static/stage-media/turn-motion-reverse.webm']])if(v.getAttribute('src')!==url)v.src=url;
loadGait(cfg.gait_manifest);}
function configActions(items){library=items||[];for(const [direction,entry]of Object.entries(directionWalks)){const rule=library.find(a=>a.id==='dafeiyu_walk_'+direction&&a.enabled!==false&&a.url);entry.available=!!rule;if(rule&&entry.video.getAttribute('src')!==rule.url)entry.video.src=rule.url;}locomotion='';const wr=library.find(a=>a.id==='dafeiyu_walk'&&a.enabled!==false&&a.url);walkAvailable=!!wr;if(wr&&walk.getAttribute('src')!==wr.url)walk.src=wr.url;for(const [id,v]of [['idle',idle],['talk',talk]]){const rule=library.find(a=>a.id===id);if(rule?.url&&v.getAttribute('src')!==rule.url)v.src=rule.url;}}
async function frameReady(v){
  // Hidden preloaded clips may stop at metadata until playback is requested.
  // play() resolves when playback starts; waiting for loadeddata first inserted
  // an unnecessary 1.2-second hold at each node boundary in embedded browsers.
  await v.play();
  if(v.requestVideoFrameCallback)await Promise.race([new Promise(resolve=>v.requestVideoFrameCallback(resolve)),delay(160)]);
}
function motionPlaybackRate(){return Math.max(.5,Math.min(2.25,(Number(stageConfig.roam_speed)||.8)/.8));}
async function show(v,name){
  const ticket=++sequence;state.transitioning=true;
  for(const clip of actor.querySelectorAll('video'))clip.style.opacity='';
  blend.style.opacity='0';
  try{await frameReady(v);}catch{
    if(ticket===sequence){state.transitioning=false;warn('动作视频无法播放，请检查动作词库。');}return false;
  }
  if(ticket!==sequence){if(v!==active)v.pause();return false;}
  // One visible video, on a decoded frame. Blending silhouettes creates ghosts.
  for(const clip of actor.querySelectorAll('video:not([data-grab-pose])')){
    clip.classList.toggle('active',clip===v);clip.style.opacity='';
    if(clip!==v)clip.pause();
  }
  active=v;blend.style.opacity='0';
  if(ticket!==sequence)return false;
  state.transitioning=false;state.action=name;state.ready=true;return true;
}
function walkVideo(direction){const entry=directionWalks[direction];return entry?.available?entry.video:walkAvailable?walk:idle;}
async function baseImmediate(name){
  if(gait&&name.startsWith('walk:')){const ticket=intent;return gait.start(name.slice(5),()=>ticket===intent&&!stopped);}
  const direction=name.startsWith('walk:')?name.slice(5):null,v=name==='talk'?talk:direction?walkVideo(direction):idle;
  v.muted=true;v.loop=true;v.playbackRate=direction?motionPlaybackRate():1;
  if(direction&&v!==active&&v.getAttribute('src')==='/static/stage-media/walk-'+direction+'.webm')await seek(v,WhaleTransitions.walkPhase(direction));
  const ok=await show(v,direction?'idle':name,160);
  if(ok){state.motionReady=!!direction;state.walking=!!direction&&v!==idle;state.walkDirection=direction;}return ok;
}
async function seek(v,time){mediaClock=null;if(v.readyState<1)await Promise.race([new Promise(resolve=>v.addEventListener('loadedmetadata',resolve,{once:true})),delay(700)]);if(!Number.isFinite(v.duration))throw Error('turn metadata missing');v.pause();if(Math.abs(v.currentTime-time)>.015){v.currentTime=time;await Promise.race([new Promise(resolve=>v.addEventListener('seeked',resolve,{once:true})),delay(500)]);}}
async function turnSegment(from,to,linked=false){const plan=WhaleTransitions.planTurn(from,to,stageConfig.turn_marks||undefined,Number(stageConfig.turn_cycle)||6);if(!plan)return;const v=plan.reverse?turnReverse:turnForward;if(linked)turnMotion={from,to,plan,video:v,progress:0,owner:intent,origin:{x:roamX,y:roamY},target:{...currentTarget}};state.turning=true;state.motionReady=false;state.turnFrom=from;state.turnTo=to;state.walking=false;state.walkDirection=null;
try{await seek(v,plan.start);v.loop=false;v.muted=true;v.playbackRate=linked?motionPlaybackRate():1;await show(v,'turn',160);const limit=performance.now()+plan.duration/v.playbackRate*1000+900;while(v.currentTime<plan.end-.018&&performance.now()<limit&&!stopped){if(linked&&turnMotion)turnMotion.progress=Math.max(0,Math.min(1,(v.currentTime-plan.start)/plan.duration));await delay(8);}if(linked&&turnMotion)turnMotion.progress=1;v.pause();state.heading=to;}catch{state.heading=to;}finally{v.playbackRate=1;state.turning=false;}}
async function face(direction,valid=()=>true,linked=false){while(poseTask){await poseTask;if(!valid())return false;}if(!valid())return false;
if(gait){if(linked&&state.heading===direction&&gait.phase==='loop')return true;
const task=gait.face(direction,valid);poseTask=task;try{return await task;}finally{if(poseTask===task)poseTask=null;}}
if(state.heading===direction){if(!linked&&!active.paused&&(active===walk||Object.values(directionWalks).some(e=>e.video===active))){state.walking=false;state.walkDirection=null;await delay(WhaleTransitions.gaitSettle(active.currentTime)*1000);}return valid();}
const task=(async()=>{if(!linked&&!active.paused&&(active===walk||Object.values(directionWalks).some(e=>e.video===active))){state.walking=false;state.walkDirection=null;await delay(WhaleTransitions.gaitSettle(active.currentTime)*1000);}await turnSegment(state.heading,direction,linked);})();poseTask=task;try{await task;}finally{if(poseTask===task)poseTask=null;}return valid();}
const nodeBuffer=video('nodeVideo');
let nodeRun=null;
function clearNodeRun(){
  if(!nodeRun)return;
  const run=nodeRun;nodeRun=null;++sequence;
  clearTimeout(run.timer);clearTimeout(run.guard);
  for(const v of [custom,nodeBuffer]){v.onended=null;v.pause();}
  state.nodeIndex=null;state.nodeName=null;
  run.resolve();
  if(run.token&&ws?.readyState===1)ws.send(JSON.stringify({kind:'nodes_done',token:run.token}));
}
async function startNodes(rule){
  let resolve;
  const done=new Promise(r=>resolve=r);
  const run=nodeRun={resolve,done,token:rule.node_token,timer:0,guard:0};
  async function play(index){
    if(nodeRun!==run)return;
    const node=rule.nodes[index];
    const clip=active===custom?nodeBuffer:custom;
    if(clip.getAttribute('src')!==node.url)clip.src=node.url;
    else clip.currentTime=0;
    clip.loop=node.when==='after';clip.muted=true;
    const shown=await show(clip,rule.id);
    if(nodeRun!==run)return;
    if(!shown){musicRule=null;await finishCustom();return;}
    clip.muted=!rule.audio||preview;
    state.nodeIndex=index;state.nodeName=node.name;
    const next=index+1<rule.nodes.length?index+1:rule.loop?0:null;
    const spare=clip===custom?nodeBuffer:custom;
    spare.onended=null;
    if(next!==null && spare.getAttribute('src')!==rule.nodes[next].url)spare.src=rule.nodes[next].url;
    function advance(){
      if(nodeRun!==run||active!==clip)return;
      clearTimeout(run.timer);clip.onended=null;
      if(next===null)finishCustom();else play(next);
    }
    if(node.when==='after')run.timer=setTimeout(advance,node.seconds*1000);
    else if(clip.ended)advance();else clip.onended=advance;
  }
  const limit=rule.loop?rule.max_seconds:rule.duration;
  run.guard=setTimeout(()=>{if(nodeRun===run){musicRule=null;warn('视频节点播放超时，已结束本次动作。');finishCustom();}},(limit+8+rule.nodes.length)*1000);
  await play(0);
}
function clearCustom(){clearNodeRun();clearTimeout(customTimer);custom.pause();customRule=null;state.customId=null;custom.onended=null;actor.classList.remove('fullscreen');$('#floorShadow').style.visibility='';}
async function prepareFront(token,action){state.preparing=true;actionPending=true;locomotion='';const ticket=++intent;clearCustom();let prefetch=Promise.resolve();if(action?.url&&action.id!=='idle'&&action.id!=='talk'){custom.muted=true;if(custom.getAttribute('src')!==action.url)custom.src=action.url;if(custom.readyState<2)prefetch=Promise.race([new Promise(resolve=>custom.addEventListener('loadeddata',resolve,{once:true})),delay(1200)]);}const valid=()=>ticket===intent&&!stopped;await face('down',valid);if(valid())await baseImmediate('idle');await prefetch;if(valid()&&token&&ws?.readyState===1)ws.send(JSON.stringify({kind:'stage_ready',token}));if(valid())actionPending=false;}
async function frontAction(task){actionPending=true;state.walking=false;state.walkDirection=null;locomotion='';const ticket=++intent;const valid=()=>ticket===intent&&!stopped;await face('down',valid);if(!valid())return;await baseImmediate('idle');if(!valid())return;actionPending=false;await task(valid);}
async function finishCustom(){if(!customRule)return;clearCustom();state.preparing=false;restUntil=performance.now()+220;if(musicActive&&musicRule){await renderCustom(musicRule);return;}await baseImmediate(state.speaking?'talk':'idle');}
async function renderCustom(rule){if(!rule?.url)return;clearCustom();customRule=rule;state.customId=rule.id;state.walking=false;state.walkDirection=null;
if(rule.id==='idle'||rule.id==='talk'){customRule=null;state.customId=null;await baseImmediate(rule.id);return;}
actor.classList.toggle('fullscreen',rule.fit==='fullscreen');if(rule.fit==='fullscreen')$('#floorShadow').style.visibility='hidden';
if(rule.nodes?.length){await startNodes(rule);return;}
if(custom.getAttribute('src')!==rule.url)custom.src=rule.url;else custom.currentTime=0;custom.loop=!!rule.loop;custom.muted=!rule.audio||preview;custom.onended=()=>finishCustom();await show(custom,rule.id);if(customRule!==rule)return;customTimer=setTimeout(()=>finishCustom(),Math.max(1,Math.min(rule.loop?1800:300,Number(rule.max_seconds)||30))*1000);}
function playCustom(rule){if(!rule?.url)return;clearCustom();state.preparing=false;frontAction(()=>renderCustom(rule));}
function startMusic(song){musicActive=true;state.music=song;state.speaking=false;state.preparing=false;clearTimeout(speechTimer);clearTimeout(captionTimer);musicRule=song?.action?{...song.action,loop:true,audio:false,max_seconds:(song.duration||600)+3}:null;frontAction(async()=>{if(musicRule)await renderCustom(musicRule);else await baseImmediate('talk');});room.music(song);text('');}
function endMusic(){room.music(null);++intent;musicActive=false;state.music=null;musicRule=null;state.preparing=false;actionPending=false;clearCustom();stopSpeech(2500);restUntil=performance.now()+2500;text('');}
function stopSpeech(settleMs=220){state.speaking=false;state.preparing=false;clearTimeout(speechTimer);if(!customRule){const ticket=++intent;actionPending=true;const valid=()=>ticket===intent&&!stopped;(async()=>{try{if(await face('down',valid)&&valid())await baseImmediate('idle');}finally{if(ticket===intent){actionPending=false;locomotion='';restUntil=performance.now()+settleMs;}}})();}captionTimer=setTimeout(()=>text(''),1800);}
function comment(m){if(m.type!=='danmaku'||m.skip)return;state.lastDanmaku=(m.test?'[模拟] ':'')+(m.desc||'');state.receivedCount++;$('#commentText').textContent=m.desc||'';$('#commentSource').textContent=(m.test?'本地模拟 · ':'')+(m.platform_name||'直播间')+'弹幕';$('#comment').classList.add('on');clearTimeout(commentTimer);commentTimer=setTimeout(()=>$('#comment').classList.remove('on'),10000);}
function receive(m){lastAlive=Date.now();if(m.kind!=='bye'){state.connected=true;actor.classList.remove('off');}if(m.kind==='bye'){petShake.cancel();petPose?.cancel();++intent;musicActive=false;musicRule=null;stopped=true;state.connected=false;state.preparing=false;actionPending=false;clearCustom();stopSpeech();actor.classList.add('off');return;}
if(m.kind==='stage_drag'&&m.client!==dragClient&&!actorDragging){remoteDragAt=performance.now();const was=remoteDragging;remoteDragging=!!m.held;moveActor(m);if(m.held&&!was)beginGrab();if(m.dizzy===true)petShake.trigger(remoteDragAt);if(m.held){petLift.move(m.x*innerWidth,remoteDragAt);petShake.move(m.x,m.y,remoteDragAt);}else endGrab();restUntil=performance.now()+650;}
if(m.kind==='stage_config')configStage(m.stage||{});if(m.kind==='actions_config')configActions(m.actions);if(m.kind==='hello'||m.kind==='status')state.live=m.status||{};if(m.kind==='event')comment(m);if(m.kind==='reply')state.lastReply=m.text||'';if(m.kind==='stage_hint'&&!state.speaking&&!customRule&&!musicActive)prepareFront(null,m.action);if(m.kind==='stage_hint_stop'&&!state.speaking&&!musicActive&&!customRule)endMusic();if(m.kind==='stage_prepare')prepareFront(m.token,m.action);if(m.kind==='custom_action')playCustom(m.action);
if(m.kind==='speak'){state.speaking=true;state.preparing=false;state.lastReply=m.text||'';text(m.text);frontAction(async()=>{if(m.action)await renderCustom(m.action);else if(!customRule)await baseImmediate('talk');if(m.token&&ws?.readyState===1)ws.send(JSON.stringify({kind:'stage_ready',token:m.token}));});clearTimeout(speechTimer);speechTimer=setTimeout(stopSpeech,(Number(m.dur)||12)*1000+2500);}
if(m.kind==='performance_stop')endMusic();if(m.kind==='speak_end')stopSpeech();if(m.kind==='hello'&&m.status?.speaking){state.speaking=true;frontAction(()=>baseImmediate('talk'));}
if(m.kind==='music_start')startMusic(m.song);if(m.kind==='music_state')room.music(m.music?.current,m.music?.elapsed||0);if(m.kind==='music_end')endMusic();if((m.kind==='hello'||m.kind==='status')&&m.status?.music){if(m.status.music.playing&&!musicActive)startMusic(m.status.music.current);else if(!m.status.music.playing&&musicActive)endMusic();}
if(m.kind==='stage_action'){clearCustom();state.preparing=false;frontAction(()=>baseImmediate(m.action==='talk'?'talk':'idle'));}}
for(const v of [idle,talk,custom])v.addEventListener('error',()=>{if(v===custom){if(nodeRun)return;warn('自定义视频加载失败，已恢复默认动作。');musicRule=null;finishCustom();}else warn('基础动作加载失败，请检查动作词库。');});
for(const entry of Object.values(directionWalks))entry.video.addEventListener('error',()=>{entry.available=false;locomotion='';});
walk.addEventListener('error',()=>{walkAvailable=false;locomotion='';});
function connect(){ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/ws?stage=1${preview?'&preview=1':''}`);ws.onopen=()=>{state.connected=true;stopped=false;lastAlive=Date.now();actor.classList.remove('off');};ws.onmessage=e=>{try{receive(JSON.parse(e.data));}catch{}};ws.onclose=()=>{state.connected=false;setTimeout(connect,1800);};}
fetch('/api/config').then(r=>r.json()).then(c=>{configStage(simulator?{...c.stage,roam_enabled:false}:c.stage||{});configActions(c.actions);}).catch(()=>{});
setInterval(()=>{if(!simulator&&(stopped||(lastAlive&&Date.now()-lastAlive>6000))){actor.classList.add('off');state.connected=false;}},1000);
async function locomote(direction){
  const ticket=intent;let complete=false;
  const valid=()=>ticket===intent&&!state.speaking&&!state.preparing&&!customRule&&!musicActive&&!stopped;
  actionPending=true;
  try{if(await face(direction,valid,true)&&valid())complete=await baseImmediate('walk:'+direction);}
  catch{state.motionReady=false;restUntil=performance.now()+350;}
  finally{if(turnMotion?.owner===ticket)turnMotion=null;if(ticket===intent){actionPending=false;if(!complete)locomotion='';}}
}
async function rest(){
  const ticket=intent;actionPending=true;
  const valid=()=>ticket===intent&&!state.speaking&&!state.preparing&&!customRule&&!musicActive&&!stopped;
  try{
    if(gait){await gait.settle();restUntil=performance.now()+2500;return;}
    state.walking=false;state.walkDirection=null;state.motionReady=false;
    if(await face('down',valid)&&valid())await baseImmediate('idle');
  }finally{if(ticket===intent)actionPending=false;}
}
function roam(frame){const dt=Math.min(.1,lastRoamFrame?(frame-lastRoamFrame)/1000:.016);lastRoamFrame=frame;const w=innerWidth,h=innerHeight,portrait=w<h,anchor=Math.max(.05,Math.min(.95,Number(stageConfig.actor_x)||.54));
if(remoteDragging&&frame-remoteDragAt>1500){remoteDragging=false;endGrab();}
petPose?.tick();
const lift=petLift.step(dt,frame,matchMedia('(prefers-reduced-motion:reduce)').matches);
actor.style.setProperty('--pet-lift',(-lift.lift*Math.min(26,actor.offsetHeight*.07)).toFixed(2)+'px');actor.style.setProperty('--pet-angle',lift.angle.toFixed(3)+'deg');actor.style.setProperty('--pet-stretch',lift.stretch.toFixed(4));
state.grabbed=actorDragging||remoteDragging;state.lift=lift.lift;
dizzyView.render(petShake,petPose?.active?(actor.querySelector('video.grab-visible')||active):active,frame,matchMedia('(prefers-reduced-motion:reduce)').matches);
const enabled=stageConfig.roam_enabled!==false,external=actorDragging||remoteDragging||petPose?.active||petShake.active||petLift.active||room.editing()||state.speaking||state.preparing||!!customRule||musicActive||!state.connected||stopped||gaitLoading||!stageInitialised;
const half=Math.min(.42,actor.offsetWidth*.24/w),low=Math.min(half+.01,anchor),high=Math.max(1-half-.01,anchor),speed=Math.max(.4,Math.min(1.8,Number(stageConfig.roam_speed)||.8)),range=Math.max(.04,Math.min(.22,Number(stageConfig.roam_range)||.18));
if(routeOrigin===null)routeOrigin=Math.floor(Date.now()/1000/(9/speed))*(9/speed)+.001;let routeTime=routeOrigin+routeOffset,target=simulatorTarget||WhaleLocomotion.targetAt(routeTime,anchor,range,speed,low,high);
if(!simulatorTarget&&enabled&&!external&&!actionPending&&!poseTask&&!state.turning&&(!gait||gait.phase==='stand')&&frame>=restUntil&&Math.hypot((target.x-roamX)*w,(target.y-roamY)*h)<Math.max(5,Math.min(14,w*.009))){
for(let jump=1;jump<=4;jump++){const shift=(9/speed)*jump,candidate=WhaleLocomotion.targetAt(routeTime+shift,anchor,range,speed,low,high);if(Math.hypot((candidate.x-target.x)*w,(candidate.y-target.y)*h)>2){routeOffset+=shift;target=candidate;lastDirection=null;break;}}}
currentTarget=target;
const clock=WhaleLocomotion.mediaStep(mediaClock,{id:active.id,time:active.currentTime,duration:active.duration,paused:active.paused,ready:active.readyState>=2&&!active.seeking,rate:active.playbackRate},dt);mediaClock=clock.next;
state.media={video:active.id,time:active.currentTime,paused:active.paused,delta:clock.seconds};
const blocked=external||actionPending||!!poseTask||state.turning||state.transitioning||frame<restUntil;
let result=WhaleLocomotion.advance({x:roamX,y:roamY},target,{width:w,height:h,low,high,anchor,speed,dt,enabled,busy:blocked,previous:lastDirection});
if(gait){
  const desired=WhaleLocomotion.advance({x:roamX,y:roamY},target,{width:w,height:h,low,high,anchor,speed,dt,enabled,busy:external,previous:lastDirection});
  const motion=gait.motion();
  result={x:roamX,y:roamY,moving:false,direction:null};
  if(motion&&!external&&enabled){
    // Start/stop movement follows the authored acceleration and media clock too.
    const dir=motion.direction,goal=(dir==='left'||dir==='right')?{x:target.x,y:roamY}:{x:roamX,y:target.y};
    if(WhaleLocomotion.directionForDelta((goal.x-roamX)*w,(goal.y-roamY)*h)===dir)
      result=WhaleLocomotion.advance({x:roamX,y:roamY},goal,{width:w,height:h,low,high,anchor,speed:.8,dt:clock.seconds*motion.gain,enabled:true,busy:false,previous:dir});
    if(!active.paused)active.playbackRate=motionPlaybackRate();
    else if(gait.phase==='loop'&&frame>=resumeAfter){resumeAfter=frame+250;active.play().catch(()=>{});}
  }
  if(!blocked){
    const dir=desired.direction,axis=(gait.direction==='left'||gait.direction==='right')?'x':'y';
    const remaining=Math.abs(target[axis]-(axis==='x'?roamX:roamY));
    const stopDistance=(axis==='x'?.045:.022)*.8*gait.stoppingSeconds();
    if(gait.phase==='loop'&&(!enabled||!desired.moving||dir!==gait.direction||remaining<=stopDistance+.001)){
      locomotion='idle';rest();
    }else if(desired.moving&&gait.phase==='stand'){
      locomotion='walk:'+dir;locomote(dir);
    }
  }
  state.linkedTurn=false;
}else{
const travelling=enabled&&!external&&turnMotion&&turnMotion.owner===intent&&active===turnMotion.video&&!active.paused;
if(travelling)turnMotion.progress=Math.max(0,Math.min(1,(active.currentTime-turnMotion.plan.start)/turnMotion.plan.duration));
const handingOff=enabled&&!external&&turnMotion&&turnMotion.owner===intent&&active===walkVideo(turnMotion.to)&&!active.paused;
if(handingOff)result=WhaleLocomotion.advance({x:roamX,y:roamY},turnMotion.target,{width:w,height:h,low,high,anchor,speed:.8,dt:clock.seconds,enabled:true,busy:false,previous:turnMotion.to});
if(state.walking&&!active.paused)active.playbackRate=motionPlaybackRate();
if(travelling){const moved=WhaleTransitions.turnTravel({x:roamX,y:roamY},turnMotion.target,turnMotion.from,turnMotion.to,turnMotion.progress,clock.seconds,.8,turnMotion.plan.reverse,{low,high,turnOrigin:turnMotion.origin});const direction=WhaleLocomotion.directionForDelta((moved.x-roamX)*w,(moved.y-roamY)*h);result={...moved,direction,moving:!!direction};}
if(!travelling&&!handingOff&&!blocked&&result.moving){
  const direction=result.direction,mode='walk:'+direction;
  if(state.heading!==direction||!state.motionReady||state.walkDirection!==direction||active!==walkVideo(direction)){
    if(locomotion!==mode){locomotion=mode;locomote(direction);}
    result={x:roamX,y:roamY,moving:false,direction:null};
  }else{
    result=WhaleLocomotion.advance({x:roamX,y:roamY},target,{width:w,height:h,low,high,anchor,speed:.8,dt:clock.seconds,enabled:true,busy:false,previous:direction});
    if(active.paused&&frame>=resumeAfter){resumeAfter=frame+250;active.play().catch(()=>{state.motionReady=false;locomotion='';});}
  }
}else if(!travelling&&!handingOff&&!blocked&&!result.moving&&locomotion!=='idle'){
  locomotion='idle';rest();
}
state.linkedTurn=!!travelling;
}
roamX=result.x;roamY=result.y;if(result.direction)lastDirection=result.direction;state.direction=result.direction;state.roaming=result.moving;state.position={x:roamX,y:roamY};
const depthScale=1-roamY;
if(!actor.classList.contains('fullscreen'))actor.style.transform='translateX(calc(-50% + '+((roamX-anchor)*w).toFixed(2)+'px)) translateY('+(-roamY*h).toFixed(2)+'px) scale('+depthScale.toFixed(4)+')';else actor.style.transform='translateX(-50%)';
const shadow=$('#floorShadow');shadow.style.left=(roamX*100)+'%';shadow.style.opacity=String(1-lift.lift*.45);shadow.style.transform='translateX(-50%) translateY('+(-roamY*h).toFixed(2)+'px) scale('+(depthScale*lift.shadow).toFixed(4)+')';requestAnimationFrame(roam);}
requestAnimationFrame(roam);window.stageSetAction=name=>receive({kind:'stage_action',action:name});idle.muted=true;idle.loop=true;idle.play().then(()=>state.ready=true).catch(()=>{});if(!simulator)connect();else state.connected=true;
if(simulator){
  const report=()=>parent.postMessage({type:'whale-simulator-state',ready:state.ready&&stageInitialised&&!gaitLoading,busy:simulatorBusy,eventId:simulatorEventId,
    phase:state.gaitPhase||'stand',heading:state.heading,position:state.position,action:state.customId||state.action,
    errors:state.errors.slice(-1)},location.origin);
  setInterval(report,250);
  addEventListener('message',async e=>{
    if(e.origin!==location.origin||e.source!==parent||e.data?.type!=='whale-simulator')return;
    const m=e.data;if(m.command==='audio-ended'&&m.id===simulatorEventId){simulatorAudioDone?.();return;}if(simulatorBusy)return;
    if(m.command==='prepare'){prepareFront(null,m.action);return;}
    if(m.command==='cancel-prepare'){endMusic();return;}
    if(m.command==='move'){
      const d=m.direction;if(!['up','down','left','right'].includes(d))return;
      stageConfig={...stageConfig,roam_enabled:true};
      const half=Math.min(.42,actor.offsetWidth*.24/innerWidth);
      simulatorTarget={x:Math.max(half+.02,Math.min(1-half-.02,roamX+(d==='left'?-.15:d==='right'?.15:0))),
        y:Math.max(0,Math.min(.1,roamY+(d==='up'?.08:d==='down'?-.08:0)))};
    }else if(m.command==='patrol'){simulatorTarget=null;stageConfig={...stageConfig,roam_enabled:true};}
    else if(m.command==='stop'){stageConfig={...stageConfig,roam_enabled:false};}
    else if(m.command==='event'&&m.payload?.event){
      simulatorBusy=true;simulatorEventId=m.id;report();
      try{
        const {event,reply,action}=m.payload;
        receive({kind:'event',...event,type:'danmaku'});
        await prepareFront(null,action);state.preparing=false;state.speaking=true;if(m.payload.music){room.music({...m.payload.music,requested_by:event.name});text('');}else text(reply);
        await frontAction(()=>action?renderCustom({...action,audio:false,...(m.payload.music?{loop:true,max_seconds:m.payload.speechSeconds+10}:{})}):baseImmediate('talk'));
        const actionTime=m.payload.music?0:action?Math.min(action.duration||5,action.max_seconds||5)*1000:2500;
        const actionFinished=!m.payload.music && action?.nodes?.length ? (nodeRun?.done || Promise.resolve()) : delay(actionTime);
        if(m.payload.speech){
          let timer;
          const sound=new Promise(resolve=>{simulatorAudioDone=resolve;timer=setTimeout(resolve,Math.min(m.payload.music?605:180,Number(m.payload.speechSeconds)||10)*1000+10000);});
          parent.postMessage({type:'whale-simulator-audio-ready',id:m.id},location.origin);
          await Promise.all([actionFinished,sound]);clearTimeout(timer);simulatorAudioDone=null;
        }else await actionFinished;
        clearCustom();room.music(null);state.speaking=false;state.preparing=false;text('');await baseImmediate('idle');
        restUntil=performance.now()+2500;
      }catch(error){warn('测试未完成：'+error.message);state.speaking=false;state.preparing=false;actionPending=false;}
      finally{simulatorBusy=false;report();}
    }
  });
}

})();
