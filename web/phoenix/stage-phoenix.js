/**
 * Phoenix Studio One · 舞台脚本
 * 说话口型由后端 phoenix_speech 时间轴驱动，表情由 reply.emotion 驱动。
 */
(() => {
  const state = {
    cfg: null,
    skin: null,
    emotion: '微笑',
    mouthTimer: 0,
    blinkTimer: 0,
    speaking: false,
  };

  const el = {
    actor: document.getElementById('actor'),
    base: document.getElementById('base'),
    face: document.getElementById('face'),
    mouth: document.getElementById('mouth'),
    caption: document.getElementById('caption'),
    hud: document.getElementById('hud'),
    title: document.getElementById('title'),
  };

  const ASSET = '/phoenix-assets/';

  function clamp01(v) { return Math.max(0, Math.min(1, v)); }

  function assetUrl(path) {
    return ASSET + path.split('/').map(encodeURIComponent).join('/');
  }

  function applyMouthClip(rect) {
    const left = clamp01(rect.x) * 100;
    const top = clamp01(rect.y) * 100;
    const right = (1 - clamp01(rect.x + rect.w)) * 100;
    const bottom = (1 - clamp01(rect.y + rect.h)) * 100;
    el.mouth.style.clipPath = `inset(${top}% ${right}% ${bottom}% ${left}% round 18px)`;
  }

  function loadSkin(skin) {
    state.skin = skin;
    state.emotion = skin.defaultExpression || '微笑';
    el.base.src = assetUrl(skin.base);
    el.face.src = assetUrl(skin.expressions[state.emotion]);
    el.mouth.src = assetUrl(skin.expressions[skin.mouthSource || '惊讶']);
    applyMouthClip(skin.mouthRect);
    el.title.textContent = skin.title;
    document.title = `Phoenix · ${skin.title}`;
  }

  function setExpression(name) {
    if (!state.skin) return;
    const skin = state.skin;
    if (!skin.expressions[name] || name === state.emotion) return;
    state.emotion = name;
    el.face.src = assetUrl(skin.expressions[name]);
  }

  function emotionFor(label) {
    const map = { happy: '微笑', smile: '微笑', joy: '微笑', surprise: '惊讶', shock: '惊讶', confident: '自信', cool: '自信' };
    if (map[label]) return map[label];
    if (label === '眨眼') return '眨眼';
    return '微笑';
  }

  function blink() {
    if (!state.skin || state.speaking) return;
    const back = state.emotion;
    el.face.src = assetUrl(state.skin.expressions['眨眼']);
    setTimeout(() => {
      if (state.skin && state.emotion === back) el.face.src = assetUrl(state.skin.expressions[back]);
    }, 120);
  }

  function scheduleBlink() {
    const delay = 2600 + Math.random() * 3800;
    state.blinkTimer = setTimeout(() => { blink(); scheduleBlink(); }, delay);
  }

  /** 播放口型时间轴 */
  function playMouth(payload) {
    clearInterval(state.mouthTimer);
    const frames = payload.mouth || [];
    const fps = payload.fps || 30;
    if (!frames.length) { el.mouth.style.opacity = 0; return; }
    state.speaking = true;
    const started = performance.now();
    let last = -1;
    state.mouthTimer = setInterval(() => {
      const idx = Math.floor((performance.now() - started) / 1000 * fps);
      if (idx >= frames.length) {
        clearInterval(state.mouthTimer);
        el.mouth.style.opacity = 0;
        state.speaking = false;
        return;
      }
      const level = frames[idx];
      if (level === last) return;
      last = level;
      el.mouth.style.opacity = level === 0 ? 0 : 0.35 + level * 0.2;
      el.mouth.style.transform = `scaleY(${1 + level * 0.05})`;
    }, Math.max(16, Math.round(1000 / fps)));
  }

  function showCaption(text) {
    if (!text) { el.caption.classList.remove('on'); return; }
    el.caption.textContent = text;
    el.caption.classList.add('on');
    clearTimeout(showCaption.timer);
    showCaption.timer = setTimeout(() => el.caption.classList.remove('on'), 8000);
  }

  function connect() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${proto}://${location.host}/ws?stage=1`);
    ws.onopen = () => { el.hud.textContent = `已连接 · ${state.skin ? state.skin.title : ''}`; };
    ws.onclose = () => { el.hud.textContent = '连接断开，5 秒后重连…'; setTimeout(connect, 5000); };
    ws.onmessage = (event) => {
      let data;
      try { data = JSON.parse(event.data); } catch (e) { return; }
      switch (data.kind) {
        case 'reply':
          setExpression(emotionFor(data.emotion || ''));
          showCaption(data.text || '');
          break;
        case 'phoenix_speech':
          setExpression(emotionFor(data.emotion || ''));
          playMouth(data);
          break;
        case 'speak_end':
          clearInterval(state.mouthTimer);
          el.mouth.style.opacity = 0;
          state.speaking = false;
          break;
        default:
          break;
      }
    };
  }

  async function boot() {
    const res = await fetch('/static/phoenix/character.json', { cache: 'no-store' });
    const cfg = await res.json();
    state.cfg = cfg;
    const params = new URLSearchParams(location.search);
    const wanted = params.get('skin');
    const skin = cfg.skins.find((s) => s.id === wanted) || cfg.skins.find((s) => s.primary) || cfg.skins[0];
    loadSkin(skin);
    scheduleBlink();
    connect();
    // 键盘 1-9、0 切皮肤，方便演播室调试
    window.addEventListener('keydown', (e) => {
      if (/^[0-9]$/.test(e.key)) {
        const id = e.key === '0' ? '10' : e.key.padStart(2, '0');
        const next = cfg.skins.find((s) => s.id === id);
        if (next) loadSkin(next);
      }
    });
  }

  boot().catch((err) => {
    el.hud.textContent = '配置加载失败：' + err.message;
  });
})();
