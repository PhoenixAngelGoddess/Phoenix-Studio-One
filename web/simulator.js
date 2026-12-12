/* Local rehearsal messages never enter the live WebSocket or broadcast queue. */
(()=>{
  const $=s=>document.querySelector(s),frame=$('#simStage');
  let queue=[],inFlight=null,ready=false,count=0,generation=0,sessionId=crypto.randomUUID();
  let audioContext=null,audioBuffer=null,audioSource=null,voiceRequest=null;
  let audioKind='speech',audioVolume=1;
  const voiceState=text=>$('#simVoiceState').textContent=text;
  async function unlockVoice(){
    try{audioContext??=new AudioContext();await audioContext.resume();return audioContext.state==='running';}
    catch{voiceState('声音暂不可播放，请再次点击发送互动重试。');return false;}
  }
  function stopAudio(){if(audioSource){audioSource.onended=null;try{audioSource.stop();}catch{}audioSource=null;}audioBuffer=null;voiceRequest?.abort();voiceRequest=null;}
  async function playVoice(id){
    if(id!==inFlight||!audioBuffer)return;
    try{
      await audioContext.resume();if(id!==inFlight)return;
      if(audioContext.state!=='running')throw Error('声音暂不可播放，请再次点击发送互动重试');
      audioSource=audioContext.createBufferSource();audioSource.buffer=audioBuffer;const gain=audioContext.createGain();gain.gain.value=audioVolume;audioSource.connect(gain);gain.connect(audioContext.destination);
      audioSource.onended=()=>{if(id!==inFlight)return;audioSource=null;voiceState(audioKind==='music'?'歌曲播放完成。':'语音播放完成。');command('audio-ended',{id});};
      audioSource.start();voiceState(audioKind==='music'?'正在播放网易云歌曲，唱歌动作循环中…':'正在播放已配置的音色…');
    }catch(e){if(id!==inFlight)return;voiceState('声音播放失败：'+e.message);command('audio-ended',{id});}
  }
  const names={down:'正面',up:'背面',left:'左侧',right:'右侧'};
  const phases={start:'起步',loop:'迈步',stop:'收步',stand:'站定',turn:'转向'};
  function command(command,extra={}){frame.contentWindow?.postMessage({type:'whale-simulator',command,...extra},location.origin);}
  function status(){
    $('#simSend').disabled=!ready;
    $('#simQueue').textContent=!ready?'正在准备画面…':inFlight?'正在预演 · 待播放 '+queue.length+' 条':queue.length?'待播放 '+queue.length+' 条':'可以发送互动。';
    $('#simCount').textContent=count+' 条互动';
  }
  function enqueue(event){if(queue.length>=8){$('#simQueue').textContent='最多等待 8 条，请播完再添加。';return;}queue.push({...event,audioReady:unlockVoice(),use_ai:$('#simAI').checked});status();pump();}
  async function pump(){
    if(!ready||inFlight||!queue.length||location.hash!=='#live-test')return;
    const id=crypto.randomUUID(),epoch=generation;inFlight=id;const {audioReady,...event}=queue.shift();status();$('#simModelState').textContent=event.use_ai?'正在根据人设生成简短回复…':'使用固定话术。';
    try{
      if(!await audioReady)throw Error('声音暂不可播放，请再次点击发送互动重试');
      if(epoch!==generation)return;
      command('prepare');event.session_id=sessionId;
      const response=await fetch('/api/simulator/event',{method:'POST',headers:{'Content-Type':'application/json','X-BVB':'1'},body:JSON.stringify(event)});
      const result=await response.json();if(epoch!==generation)return;
      if(!response.ok||!result.ok)throw Error(result.error||'测试未完成');
      $('#simModelState').textContent=result.music_query?'网易云点歌，无需模型回复。':result.model_error?'模型调用失败：'+result.model_error+'；本条使用备用话术。':'回复来源：'+result.reply_source;
      audioBuffer=null;audioKind='speech';audioVolume=1;command('prepare',{action:result.action});
      if(result.music_query){
        voiceState('正在从网易云加载歌曲…');voiceRequest=new AbortController();
        try{
          const music=await fetch('/api/simulator/music',{method:'POST',headers:{'Content-Type':'application/json','X-BVB':'1'},body:JSON.stringify({query:result.music_query}),signal:voiceRequest.signal});
          if(!music.ok){const failure=await music.json();throw Error(failure.error||'歌曲加载失败');}
          const song=JSON.parse(decodeURIComponent(music.headers.get('X-Music-Song')));
          const bytes=await music.arrayBuffer();if(epoch!==generation)return;
          if(!audioContext)throw Error('声音暂不可播放，请再次点击发送互动重试');
          const decoded=await audioContext.decodeAudioData(bytes);if(epoch!==generation)return;
          audioBuffer=decoded;audioKind='music';audioVolume=Math.max(0,Math.min(1,Number(music.headers.get('X-Music-Volume')??60)/100));
          result.speech=true;result.speechSeconds=decoded.duration;result.music=song;
          result.reply='网易云 · '+song.name+(song.artist?' / '+song.artist:'');
          voiceState('歌曲已准备，等待人物转身后播放。');
        }catch(e){if(epoch!==generation)return;voiceState('网易云未播放：'+e.message);throw e;}
        finally{if(epoch===generation)voiceRequest=null;}
      }else{
        voiceState('正在用已配置的音色合成回复…');voiceRequest=new AbortController();
        try{
          const speech=await fetch('/api/speech/preview',{method:'POST',headers:{'Content-Type':'application/json','X-BVB':'1'},body:JSON.stringify({text:result.reply}),signal:voiceRequest.signal});
          if(!speech.ok){const failure=await speech.json();throw Error(failure.error||'语音合成失败');}
          const bytes=await speech.arrayBuffer();if(epoch!==generation)return;
          if(!audioContext)throw Error('声音暂不可播放，请再次点击发送互动重试');
          const decoded=await audioContext.decodeAudioData(bytes);if(epoch!==generation)return;
          audioBuffer=decoded;result.speech=true;result.speechSeconds=decoded.duration;
          voiceState('语音已准备，等待人物转身后播放。');
        }catch(e){if(epoch!==generation)return;voiceState('语音未播放：'+e.message+'；本次联动已停止，请重试。');throw e;}
        finally{if(epoch===generation)voiceRequest=null;}
      }
      const label=result.action?'命中「'+result.action.name+'」':'未命中动作，使用说话动作';
      $('#simMatch').textContent=label;$('#simReply').textContent=(result.music?'正在点播：':(result.reply_source||'回复')+'：')+result.reply;
      if(count===0)$('#simFeed').replaceChildren();count++;
      const li=document.createElement('li'),small=document.createElement('small');
      small.textContent=result.event.platform_name+' · '+label;
      li.append(small,document.createTextNode(result.event.desc));$('#simFeed').prepend(li);
      while($('#simFeed').children.length>30)$('#simFeed').lastElementChild.remove();
      command('event',{id,payload:result});status();
    }catch(e){if(epoch!==generation)return;inFlight=null;command('cancel-prepare');$('#simMatch').textContent=e.message;status();pump();}
  }
  addEventListener('message',e=>{
    if(e.origin!==location.origin||e.source!==frame.contentWindow)return;
    if(e.data?.type==='whale-simulator-audio-ready'){playVoice(e.data.id);return;}
    if(e.data?.type!=='whale-simulator-state')return;
    const m=e.data;ready=!!m.ready;
    $('#simMotionState').textContent=m.errors?.length?m.errors[0]:(m.busy?'互动中 · ':'')+(names[m.heading]||'正面')+' · '+(phases[m.phase]||'待机');
    if(inFlight&&m.eventId===inFlight&&!m.busy){stopAudio();inFlight=null;}
    status();pump();
  });
  const draft=(type=$('#simType').value,text=$('#simText').value.trim())=>({platform:$('#simPlatform').value,name:$('#simName').value.trim()||'测试观众',type,text});
  $('#simForm').onsubmit=e=>{e.preventDefault();enqueue(draft());};
  document.querySelectorAll('[data-sim-text]').forEach(b=>b.onclick=()=>{$('#simType').value='danmaku';$('#simText').value=b.dataset.simText;enqueue(draft('danmaku',b.dataset.simText));});
  document.querySelectorAll('[data-sim-move]').forEach(b=>b.onclick=()=>{if(inFlight){$('#simQueue').textContent='当前互动结束后再测试方向。';return;}command('move',{direction:b.dataset.simMove});});
  $('#simPatrol').onclick=()=>command('patrol');$('#simStop').onclick=()=>command('stop');
  function reset(){generation++;sessionId=crypto.randomUUID();queue=[];inFlight=null;ready=false;count=0;stopAudio();voiceState('使用“语音”页已保存的音色。');$('#simModelState').textContent='使用“连接与回复”页的人设与回复长度。';$('#simFeed').replaceChildren();$('#simMatch').textContent='等待测试。';$('#simReply').textContent='';status();}
  function resetStage(){reset();frame.src='/stage?preview=1&simulator=1&v=0.6.2&reset='+generation;}
  $('#simReset').onclick=resetStage;
  $('#simMusicStop').onclick=()=>{resetStage();voiceState('已停止测试声音并清空测试队列。');};
  function requestSong(query){
    if(!query){voiceState('先填写歌名、歌手或网易云歌曲链接。');$('#simMusicQuery').focus();return;}
    $('#simText').value='点歌 '+query;$('#simType').value='danmaku';enqueue(draft('danmaku','点歌 '+query));
  }
  $('#simSing').onclick=()=>requestSong($('#simMusicQuery').value.trim());
  $('#simMusicPlay').onclick=()=>requestSong($('#simMusicQuery').value.trim());
  $('#simMusicSearch').onclick=async()=>{
    const query=$('#simMusicQuery').value.trim();if(!query){$('#simMusicQuery').focus();return;}
    const epoch=generation;$('#simMusicSearch').disabled=true;voiceState('正在搜索网易云…');
    try{
      const response=await fetch('/api/music/search',{method:'POST',headers:{'Content-Type':'application/json','X-BVB':'1'},body:JSON.stringify({query})});
      const result=await response.json();if(epoch!==generation)return;if(!response.ok||!result.ok)throw Error(result.error||'搜索失败');
      $('#simMusicResults').replaceChildren();
      for(const song of result.songs){const li=document.createElement('li'),span=document.createElement('span'),button=document.createElement('button');span.textContent=song.name+' / '+song.artist;button.textContent='唱这首';button.onclick=()=>requestSong(String(song.id));li.append(span,button);$('#simMusicResults').append(li);}
      voiceState(result.songs.length?'请选择要播放的歌曲。':'没有找到歌曲，请补充歌手。');
    }catch(e){if(epoch===generation)voiceState('网易云搜索失败：'+e.message);}finally{$('#simMusicSearch').disabled=false;}
  };
  $('#simSequence').onclick=()=>{for(const [type,text]of [['enter',''],['danmaku','你好，打个招呼'],['gift',''],['danmaku','跳个舞吧']])enqueue(draft(type,text));};
  for(const [id,tall]of [['simWide',false],['simTall',true]])$('#'+id).onclick=()=>{$('#simFrame').classList.toggle('portrait',tall);$('#simWide').classList.toggle('on',!tall);$('#simTall').classList.toggle('on',tall);};
  addEventListener('hashchange',()=>{if(location.hash!=='#live-test')reset();});
  addEventListener('pagehide',stopAudio);
  status();
})();
