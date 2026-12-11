// 화면에 쓰는 순수 계산 (서버의 같은 규칙을 그대로 옮김). 정답지 시험: lib.test.ts

/** 비교용: 소문자로, 띄어쓰기와 칸 경계(|)를 뺀다. 서버 hff/schema.py normalize와 같다. */
export function normalize(text: string): string {
  return (text || "").toLowerCase().replace(/\s+/g, "").replaceAll("|", "");
}

const esc = (c: string) => c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** 글에서 찾은 말의 자리들 [시작, 끝]. 띄어쓰기·대소문자는 무시하고, 겹치는 자리는 합친다. */
export function spans(text: string, words: string[]): [number, number][] {
  const found: [number, number][] = [];
  for (const w of words) {
    const chars = Array.from(normalize(w));
    if (!chars.length) continue;
    const re = new RegExp(chars.map(esc).join("\\s*"), "gi");
    for (const m of text.matchAll(re)) {
      if (m[0].length) found.push([m.index!, m.index! + m[0].length]);
    }
  }
  found.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const merged: [number, number][] = [];
  for (const [s, e] of found) {
    const last = merged[merged.length - 1];
    if (last && s <= last[1]) last[1] = Math.max(last[1], e);
    else merged.push([s, e]);
  }
  return merged;
}

/** 쉼표로 여러 단어를 쓴 경우: [앞부분, 마지막 단어]. 추천은 마지막 단어에 대해서만. */
export function lastPart(value: string): [string, string] {
  const i = value.lastIndexOf(",");
  return i < 0 ? ["", value] : [value.slice(0, i + 1), value.slice(i + 1)];
}

/** 자동완성 추천: 앞이 맞는 말 먼저, 그다음 중간에 든 말. 최대 limit개. 친 말과 똑같은 말은 뺀다. */
export function suggest(words: [string, string][], typed: string, limit = 12): string[] {
  const nq = typed.toLowerCase().replace(/\s+/g, "");
  if (!nq) return [];
  const starts: string[] = [];
  const has: string[] = [];
  for (const [w, n] of words) {
    if (n === nq) continue;
    if (n.startsWith(nq)) {
      if (starts.length < 40) starts.push(w);
    } else if (n.includes(nq) && has.length < 40) has.push(w);
    if (starts.length >= 40) break;
  }
  return starts.concat(has).slice(0, limit);
}

const QUESTION = /(\?|？|뭐|무엇|어떤|어떻게|얼마|몇|언제|왜|차이|비교|알려|있어|있나|되나|가능|인가|인지|할까|일까|나요|까요|어요|줘)/;

/** 문장으로 물은 것처럼 보이면 true (그때만 AI가 바로 답한다). 서버 hff/ai.py looks_like_question과 같다. */
export function looksLikeQuestion(text: string): boolean {
  const t = (text || "").trim();
  return t.split(/\s+/).filter(Boolean).length >= 2 && QUESTION.test(t);
}

/** 날짜 '20261210' → '2026-12-10' (8자리 숫자일 때만) */
export function fmtDate(v: unknown): string {
  const s = String(v ?? "");
  return /^\d{8}$/.test(s) ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6)}` : s;
}
