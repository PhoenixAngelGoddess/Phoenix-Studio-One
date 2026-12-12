(()=>{
  const $=s=>document.querySelector(s),frame=$('#stageView');
  const names={actor:'鲸鱼娘',brand:'直播间名牌',music:'正在播放',request:'点歌提示',comment:'观众弹幕',caption:'回复气泡',clock:'海底时钟',note:'心情留言牌',stars:'海星挂饰',bubbles:'珍珠泡泡'};
  let selected='actor',opened=false,saving=Promise.resolve();
  function send(type,extra={}){frame.contentWindow?.postMessage({type,...extra},location.origin);}
  function stage(){return window.Studio?.cfg?.stage;}
  function accept(cfg){if(!window.Studio?.cfg)return;window.Studio.cfg.stage=cfg;$('#actorX').value=cfg.actor_x;$('#actorHeight').value=cfg.actor_height;$('#roamEnabled').checked=cfg.roam_enabled;render();}
  function render(){const cfg=stage();if(!cfg)return;const actor=selected==='actor',item=actor?{x:cfg.actor_x,y:cfg.actor_y||0,scale:cfg.actor_height,enabled:true}:cfg.widgets?.[selected];if(!item)return;
    $('#layoutSelection').textContent=names[selected];$('#layoutX').value=Math.round(item.x*100);$('#layoutY').value=Math.round(item.y*100);$('#layoutYLabel').textContent=actor?'距底部（%）':'距顶部（%）';
    $('#layoutScale').min=actor?.25:.55;$('#layoutScale').max=actor?.98:1.8;$('#layoutScale').value=item.scale;$('#layoutScaleValue').textContent=Math.round(item.scale*100)+'%';
    $('#layoutEnabledRow').hidden=actor;$('#layoutThemeRow').hidden=actor;$('#layoutTextRow').hidden=!['note','request','brand'].includes(selected);$('#layoutEnabled').checked=item.enabled!==false;$('#layoutTheme').value=item.theme||'pearl';$('#layoutText').value=selected==='brand'?cfg.title:item.text||'';
    $('#layoutX').min=actor?5:0;$('#layoutX').max=actor?95:98;$('#layoutY').max=actor?75:98;
    for(const el of $('#layoutComponents').children){const id=el.dataset.item;el.classList.toggle('chosen',selected===id);el.classList.toggle('shown',id==='actor'||cfg.widgets?.[id]?.enabled!==false);el.setAttribute('aria-pressed',selected===id?'true':'false');}
  }
  async function save(item,patch,reset=false){
    $('#layoutSaveState').textContent='正在保存…';
    saving=saving.catch(()=>{}).then(async()=>{try{const r=await fetch('/api/stage/layout',{method:'POST',headers:{'Content-Type':'application/json','X-BVB':'1'},body:JSON.stringify(reset?{reset:true}:{item,patch})});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'保存失败');accept(d.stage);send('whale-layout-config',{stage:d.stage});$('#layoutSaveState').textContent='已自动保存';}catch(e){$('#layoutSaveState').textContent='未保存：'+e.message;}});return saving;
  }
  for(const [id,name]of Object.entries(names)){const button=document.createElement('button');button.type='button';button.dataset.item=id;button.textContent=name;button.onclick=()=>{selected=id;render();send('whale-layout-highlight',{item:id});if(id!=='actor'&&stage()?.widgets?.[id]?.enabled===false)save(id,{enabled:true});};$('#layoutComponents').append(button);}
  $('#editRoom').onclick=()=>{opened=!opened;$('#roomEditor').hidden=!opened;$('#editRoom').textContent=opened?'完成布置':'布置直播间';$('#editRoom').setAttribute('aria-expanded',String(opened));send('whale-layout-edit',{enabled:opened});render();};
  $('#layoutEnabled').onchange=()=>save(selected,{enabled:$('#layoutEnabled').checked});
  $('#layoutTheme').onchange=()=>save(selected,{theme:$('#layoutTheme').value});
  $('#layoutScale').oninput=()=>{$('#layoutScaleValue').textContent=Math.round(Number($('#layoutScale').value)*100)+'%';};
  $('#layoutScale').onchange=()=>save(selected,selected==='actor'?{actor_height:Number($('#layoutScale').value)}:{scale:Number($('#layoutScale').value)});
  function coordinates(){const x=Number($('#layoutX').value)/100,y=Number($('#layoutY').value)/100;save(selected,selected==='actor'?{actor_x:x,actor_y:y,roam_enabled:false}:{x,y});}
  $('#layoutX').onchange=$('#layoutY').onchange=coordinates;
  $('#layoutText').onchange=async()=>{if(selected==='brand'){
    try{const r=await fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json','X-BVB':'1'},body:JSON.stringify({stage:{title:$('#layoutText').value.slice(0,32)}})});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.error||'保存失败');stage().title=$('#layoutText').value.slice(0,32);$('#stageTitle').value=stage().title;$('#layoutSaveState').textContent='已自动保存';}catch(e){$('#layoutSaveState').textContent=e.message;}
  }else save(selected,{text:$('#layoutText').value});};
  $('#resetRoomWidgets').onclick=()=>save('',{},true);
  addEventListener('whale-config',render);
  addEventListener('message',e=>{if(e.origin!==location.origin||e.source!==frame.contentWindow)return;const m=e.data;if(m?.type==='whale-layout-ready')send('whale-layout-edit',{enabled:opened});if(m?.type==='whale-layout-select'&&names[m.item]){selected=m.item;render();}if(m?.type==='whale-layout-saved'){accept(m.stage);$('#layoutSaveState').textContent='已自动保存';}if(m?.type==='whale-layout-error')$('#layoutSaveState').textContent='未保存：'+m.error;});
  frame.addEventListener('load',()=>send('whale-layout-edit',{enabled:opened}));
  render();
})();
