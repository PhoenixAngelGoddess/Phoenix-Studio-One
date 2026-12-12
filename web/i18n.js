/* Phoenix Studio One · UI i18n engine
 * 5 languages: zh-CN (source), zh-TW, en, ja, ko
 * Strategy: the Chinese source text is the key; dictionaries map it to the target language.
 * Text nodes and a few attributes are translated in place, so upstream markup stays untouched.
 */
(function () {
  var LANGS = [
    { code: 'zh-CN', label: '简体中文' },
    { code: 'zh-TW', label: '繁體中文' },
    { code: 'en', label: 'English' },
    { code: 'ja', label: '日本語' },
    { code: 'ko', label: '한국어' }
  ];
  var CJK = /[\u3400-\u9fff]/;
  var SKIP_TAGS = /^(SCRIPT|STYLE|TEXTAREA|CODE|PRE)$/;
  var ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  var dicts = window.PS_I18N || {};
  var current = 'zh-CN';
  var PUNCT = { '。': '.', '、': ',', '；': ';', '，': ',', '：': ':' };

  function norm(s) { return String(s).replace(/\s+/g, ' ').trim(); }

  function detect() {
    var m = /[?&]lang=([A-Za-z-]+)/.exec(location.search);
    if (m) {
      var q = m[1];
      if (q === 'zh-CN' || dicts[q]) {
        try { localStorage.setItem('ps-lang', q); } catch (e) {}
        return q;
      }
    }
    try {
      var saved = localStorage.getItem('ps-lang');
      if (saved && (saved === 'zh-CN' || dicts[saved])) return saved;
    } catch (e) {}
    var build = window.PS_BUILD_LANG;
    if (build && (build === 'zh-CN' || dicts[build])) return build;
    var n = (navigator.language || 'zh-CN');
    if (/^zh[-_](TW|HK|MO|Hant)/i.test(n)) return 'zh-TW';
    if (/^zh/i.test(n)) return 'zh-CN';
    if (/^ja/i.test(n)) return 'ja';
    if (/^ko/i.test(n)) return 'ko';
    if (/^en/i.test(n)) return 'en';
    return 'zh-CN';
  }

  function lookup(text) {
    if (current === 'zh-CN') return null;
    var d = dicts[current];
    if (!d) return null;
    var k = norm(text);
    if (!k || !CJK.test(k)) return null;
    var v = d[k];
    if (v === undefined) return null;
    return v;
  }

  function trTextNode(node) {
    var raw = node.nodeValue;
    if (!raw) return;
    var only = raw.trim();
    if ((current === 'en' || current === 'ko') && only.length === 1 && PUNCT[only]) {
      node.nodeValue = raw.replace(only, PUNCT[only]);
      return;
    }
    if (!CJK.test(raw)) return;
    var lead = raw.match(/^\s*/)[0];
    var tail = raw.match(/\s*$/)[0];
    var v = lookup(raw);
    if (v === null) return;
    var next = lead + v + tail;
    if (next !== raw) node.nodeValue = next;
  }

  function trAttrs(el) {
    for (var i = 0; i < ATTRS.length; i++) {
      var a = ATTRS[i];
      var val = el.getAttribute && el.getAttribute(a);
      if (!val || !CJK.test(val)) continue;
      var v = lookup(val);
      if (v === null) continue;
      if (el.getAttribute(a) !== v) el.setAttribute(a, v);
    }
  }

  function walk(root) {
    if (!root) return;
    if (root.nodeType === 3) { trTextNode(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9) return;
    if (root.nodeType === 1) {
      if (SKIP_TAGS.test(root.tagName) || root.hasAttribute('data-i18n-skip')) return;
      trAttrs(root);
      var ph = root.getAttribute && root.getAttribute('placeholder');
      if (ph) { var tv = lookup(ph); if (tv !== null) root.setAttribute('placeholder', tv); }
    }
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, {
      acceptNode: function (n) {
        if (n.nodeType === 1 && (SKIP_TAGS.test(n.tagName) || n.hasAttribute('data-i18n-skip'))) return NodeFilter.FILTER_REJECT;
        if (n.nodeType === 1) trAttrs(n);
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    var n;
    while ((n = walker.nextNode())) {
      if (n.nodeType === 3) trTextNode(n);
    }
  }

  var pending = null;
  function translateSoon(node) {
    if (pending) return;
    pending = setTimeout(function () {
      pending = null;
      walk(node || document.body);
    }, 60);
  }

  function buildSelect() {
    var sel = document.getElementById('langSel');
    if (!sel || sel.dataset.ready) return;
    sel.dataset.ready = '1';
    sel.setAttribute('aria-label', 'Language');
    sel.setAttribute('data-i18n-skip', '');
    sel.innerHTML = '';
    for (var i = 0; i < LANGS.length; i++) {
      var o = document.createElement('option');
      o.value = LANGS[i].code;
      o.textContent = LANGS[i].label;
      sel.appendChild(o);
    }
    sel.value = current;
    sel.addEventListener('change', function () {
      try { localStorage.setItem('ps-lang', sel.value); } catch (e) {}
      location.reload();
    });
  }

  function boot() {
    current = detect();
    document.documentElement.setAttribute('lang', current === 'zh-CN' ? 'zh-CN' : current);
    buildSelect();
    if (current !== 'zh-CN') {
      walk(document.body);
      document.title = lookup(document.title) || document.title;
      if (window.MutationObserver) {
        new MutationObserver(function (muts) {
          for (var i = 0; i < muts.length; i++) {
            var m = muts[i];
            if (m.type === 'childList') {
              for (var j = 0; j < m.addedNodes.length; j++) translateSoon(m.addedNodes[j]);
            } else if (m.type === 'characterData') {
              translateSoon(m.target.parentNode);
            }
          }
        }).observe(document.body, { childList: true, subtree: true, characterData: true });
      }
      /* safety net: live status lines are rewritten by the app every second */
      setInterval(function () { walk(document.body); }, 300);
    }
  }

  window.PS_I18N = window.PS_I18N || {};
  window.PS_I18N_LANGS = LANGS;
  window.PS_I18N_CURRENT = function () { return current; };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
