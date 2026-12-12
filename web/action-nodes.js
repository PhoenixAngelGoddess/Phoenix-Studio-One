(() => {
  const panel = document.querySelector('#nodeEditor');
  const rows = document.querySelector('#nodeRows');
  const add = document.querySelector('#addNode');
  const get = (row, key) => row.querySelector('[data-field="'+key+'"]');
  let clips = new Map();
  let first = null;

  function refresh() {
    const list = [...rows.children];
    list.forEach((row, index) => {
      row.querySelector('legend').textContent = '节点 ' + (index + 1);
      get(row,'up').disabled = index === 0;
      get(row,'down').disabled = index === list.length - 1;
    });
    add.disabled = list.length >= 24;
    for(const id of ['actionFile','actionBackground','actionSeconds']){
      const input=document.getElementById(id);
      input.closest('label').hidden=!!list.length;
      input.disabled=!!list.length;
    }
  }

  function append(node = {}) {
    const row = document.querySelector('#nodeTemplate').content.firstElementChild.cloneNode(true);
    const source = get(row,'clip');
    for(const [url, clip] of clips) source.add(new Option(clip.name,url));
    source.add(new Option('上传新视频…','upload'));
    source.value = node.url || (clips.keys().next().value ?? 'upload');
    get(row,'name').value = node.name || '';
    get(row,'when').value = node.when || 'ended';
    get(row,'seconds').value = node.seconds || 2;
    function fields() {
      const file = source.value === 'upload', timed = get(row,'when').value === 'after';
      row.querySelectorAll('[data-upload]').forEach(el => el.hidden = !file);
      get(row,'file').required = file;
      get(row,'seconds').closest('label').hidden = !timed;
      get(row,'seconds').disabled = !timed;
    }
    source.onchange = fields;
    get(row,'when').onchange = fields;
    get(row,'remove').onclick = () => {row.remove();refresh();};
    get(row,'up').onclick = () => {rows.insertBefore(row,row.previousElementSibling);refresh();};
    get(row,'down').onclick = () => {rows.insertBefore(row.nextElementSibling,row);refresh();};
    rows.append(row);
    fields();
    refresh();
  }

  add.onclick = () => {
    if(!rows.children.length && first) append(first);
    append();
  };

  function open(action, library) {
    rows.replaceChildren();
    clips = new Map();
    for(const a of library) for(const c of [a,...(a.nodes || [])]){
      if(c.url && !clips.has(c.url)) clips.set(c.url,{name:c.name, duration:c.nodes?.length?0:c.duration});
    }
    first = action?.url ? {url:action.url,name:action.name} : null;
    panel.hidden = !!action && (['idle','talk','dafeiyu_turn'].includes(action.id) || action.id.startsWith('dafeiyu_walk'));
    (action?.nodes || []).forEach(append);
    refresh();
  }

  async function durationOf(url) {
    const known = Number(clips.get(url)?.duration);
    if(known > 0) return known;
    const v = document.createElement('video');
    try {
      return await new Promise((resolve,reject) => {
        const fail=()=>reject(Error('无法读取节点时长，请重新导入视频'));
        const timer=setTimeout(fail,6000);
        v.onloadedmetadata=()=>{clearTimeout(timer);Number.isFinite(v.duration)?resolve(v.duration):fail();};
        v.onerror=()=>{clearTimeout(timer);fail();};
        v.preload='metadata';v.src=url;
      });
    } finally { v.onloadedmetadata=v.onerror=null; v.removeAttribute('src'); v.load(); }
  }

  async function read(upload) {
    const nodes=[];
    for(const row of rows.children){
      const source=get(row,'clip');
      let url=source.value;
      if(url==='upload'){
        const file=get(row,'file').files[0];
        if(!file) throw Error('请为节点选择视频');
        const imported=await upload(file,get(row,'background').value);
        url=imported.url;
        clips.set(url,{name:file.name,duration:imported.duration});
        source.add(new Option(file.name,url));source.value=url;source.onchange();
      }
      const node={url, name:get(row,'name').value.trim() || clips.get(url).name, when:get(row,'when').value};
      node.name=node.name.slice(0,40);
      node.duration=await durationOf(url);
      if(node.when==='after') node.seconds=Number(get(row,'seconds').value);
      nodes.push(node);
    }
    return nodes;
  }
  window.WhaleActionNodes={open,read};
})();
