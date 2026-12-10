"""자동완성 검색칸 (Streamlit 사용자 정의 부품).

- 글자를 칠 때마다 서버에 묻지 않고, 브라우저가 미리 받아 둔 목록(vocab)에서 바로 거른다 → 지연 없음.
- 쉼표로 여러 단어를 쓰면 '마지막 단어'에 대해서만 추천한다.
- 엔터: 친 글자 그대로 검색 (추천을 ↑↓로 골랐으면 그 말로). 목록을 누르면 그 말로 바뀌고 바로 검색.
- 오른쪽 ✕: 한 번에 지우기.
"""
from __future__ import annotations

import streamlit as st

CSS = """
.sb{position:relative;width:100%;font-family:var(--st-font, inherit)}
.sb input{box-sizing:border-box;width:100%;height:2.5rem;padding:0 2.3rem 0 .75rem;border-radius:.5rem;
  border:1px solid transparent;background:var(--st-secondary-background-color,#f0f2f6);
  color:var(--st-text-color,#31333f);font-size:1rem;outline:none}
.sb input:focus{border-color:var(--st-primary-color,#e4572e)}
.sb .x{position:absolute;right:.55rem;top:50%;transform:translateY(-50%);width:1.35rem;height:1.35rem;
  border:none;border-radius:50%;background:#c9c4bf;color:#fff;font-size:.72rem;line-height:1;cursor:pointer;
  display:none;padding:0}
.sb .x:hover{background:#8a847e}
.sb.has .x{display:block}
.sb ul{position:absolute;left:0;right:0;top:calc(100% + 4px);z-index:1000;margin:0;padding:.25rem 0;list-style:none;
  background:var(--st-background-color,#fff);border:1px solid #e6e0da;border-radius:.5rem;
  box-shadow:0 8px 24px rgba(0,0,0,.12);max-height:18rem;overflow:auto;display:none}
.sb.open ul{display:block}
.sb li{padding:.42rem .8rem;cursor:pointer;font-size:.95rem;color:var(--st-text-color,#31333f);white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}
.sb li.on,.sb li:hover{background:var(--st-secondary-background-color,#f4f1ee)}
.sb li b{color:var(--st-primary-color,#e4572e);font-weight:700}
.sb .hint{padding:.3rem .8rem;font-size:.78rem;color:#9a938c}
"""

JS = r"""
const VOCAB = (window.__hffVocab = window.__hffVocab || {});
function load(url) {
  if (!url) return Promise.resolve([]);
  if (!VOCAB[url]) VOCAB[url] = fetch(url).then(r => r.ok ? r.json() : []).catch(() => [])
    .then(words => words.map(w => [w, w.toLowerCase().replace(/\s+/g, '')]));
  return VOCAB[url];
}
const esc = s => s.replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let box = parentElement.querySelector('.sb');
  if (!box) {
    box = document.createElement('div');
    box.className = 'sb';
    box.innerHTML = '<input type="text" autocomplete="off" spellcheck="false"><button class="x" title="지우기">✕</button><ul></ul>';
    parentElement.appendChild(box);
    const input = box.querySelector('input'), list = box.querySelector('ul'), x = box.querySelector('.x');
    let items = [], on = -1, committed = null;
    const send = (v) => { committed = v; box.__send('submit', v); };
    const close = () => { box.classList.remove('open'); on = -1; };
    const lastPart = () => { const v = input.value; const i = v.lastIndexOf(','); return [v.slice(0, i + 1), v.slice(i + 1)]; };
    const render = (q) => {
      if (!items.length) { close(); return; }
      list.innerHTML = items.map((w, i) => {
        const k = w.toLowerCase(); const j = k.indexOf(q.toLowerCase());
        const html = j >= 0 && q ? esc(w.slice(0, j)) + '<b>' + esc(w.slice(j, j + q.length)) + '</b>' + esc(w.slice(j + q.length)) : esc(w);
        return '<li data-i="' + i + '"' + (i === on ? ' class="on"' : '') + '>' + html + '</li>';
      }).join('');
      box.classList.add('open');
    };
    const suggest = async () => {
      box.classList.toggle('has', !!input.value);
      const [, part] = lastPart(); const q = part.trim(); const nq = q.toLowerCase().replace(/\s+/g, '');
      if (!nq) { items = []; close(); return; }
      const words = await load(box.dataset.url);
      const starts = [], has = [];
      for (const [w, n] of words) {
        if (n === nq) continue;
        if (n.startsWith(nq)) { if (starts.length < 40) starts.push(w); }
        else if (n.includes(nq)) { if (has.length < 40) has.push(w); }
        if (starts.length >= 40) break;
      }
      items = starts.concat(has).slice(0, 12); on = -1; render(q);
    };
    const pick = (w) => { const [head] = lastPart(); input.value = (head ? head + ' ' : '') + w; close(); box.classList.add('has'); send(input.value); };
    input.addEventListener('input', suggest);
    input.addEventListener('focus', () => { if (input.value) suggest(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' && items.length) { on = (on + 1) % items.length; render(lastPart()[1].trim()); e.preventDefault(); }
      else if (e.key === 'ArrowUp' && items.length) { on = (on - 1 + items.length) % items.length; render(lastPart()[1].trim()); e.preventDefault(); }
      else if (e.key === 'Enter') { e.preventDefault(); if (on >= 0 && box.classList.contains('open')) pick(items[on]); else { close(); send(input.value); } }
      else if (e.key === 'Escape') close();
    });
    input.addEventListener('blur', () => setTimeout(() => { close(); if (input.value !== committed) send(input.value); }, 150));
    list.addEventListener('mousedown', (e) => { const li = e.target.closest('li'); if (li) { e.preventDefault(); pick(items[+li.dataset.i]); } });
    x.addEventListener('mousedown', (e) => { e.preventDefault(); input.value = ''; box.classList.remove('has'); close(); send(''); input.focus(); });
    box.__input = input; box.__setCommitted = (v) => { committed = v; }; box.__pending = () => committed;
  }
  box.__send = setTriggerValue;
  box.dataset.url = data.vocab || '';
  const input = box.__input;
  const v = data.value || '';
  // 처음 그릴 때만, 또는 서버가 값을 바꿨을 때(초기화·다른 화면에서 넘어옴)만 칸을 덮어쓴다.
  // (다시 그리는 도중 잠깐 옛 값이 오는 경우가 있어서, 같은 값이면 사용자가 치고 있는 글을 건드리지 않는다)
  if (box.dataset.value === undefined) { input.value = v; box.__setCommitted(v); }
  else if (v !== box.dataset.value) {
    if (v !== box.__pending()) input.value = v;
    box.__setCommitted(v);
  }
  box.dataset.value = v;
  box.classList.toggle('has', !!input.value);
  input.setAttribute('aria-label', data.label || '검색어');
  input.placeholder = data.placeholder || '';
}
"""

_component = st.components.v2.component("hff_searchbox", css=CSS, js=JS)


def _submitted(key: str) -> str | None:
    """이번에 사용자가 확정한 글 (없으면 None). 부품 상태는 session_state[key]에 들어 있다."""
    state = st.session_state.get(key)
    if state is None:
        return None
    try:
        return state["submit"] if "submit" in state else None
    except TypeError:
        return getattr(state, "submit", None)


def searchbox(key: str, value: str, vocab_url: str | None, label: str = "검색어",
              on_submit=None) -> None:
    """자동완성 검색칸. 사용자가 검색을 확정하면(엔터·목록 선택·지우기·칸 벗어나기)
    그리기 '전에' on_submit(글)이 불린다 → 이번 화면을 그릴 때 이미 새 글로 찾는다.
    (그린 뒤에 값을 받으면 한 박자 늦어져서, 다음에 옛 글로 칸을 덮어쓰는 문제가 있었다)"""
    def _cb():
        v = _submitted(key)
        if v is not None and on_submit:
            on_submit(v)
    _component(key=key, data={"value": value or "", "vocab": vocab_url or "", "label": label},
               on_submit_change=_cb)
