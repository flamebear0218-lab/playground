// 여러 화면에서 같이 쓰는 작은 부품들
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Me, Meta } from "../api";
import { spans } from "../lib";

export const MetaContext = createContext<Meta | null>(null);
export const MeContext = createContext<Me | null>(null);

export function useMeta(): Meta {
  const m = useContext(MetaContext);
  if (!m) throw new Error("meta 없음");
  return m;
}

export function useMe(): Me {
  const m = useContext(MeContext);
  if (!m) throw new Error("me 없음");
  return m;
}

/** 찾은 말을 칠한 글 */
export function Mark({ text, words }: { text: unknown; words: string[] }) {
  const s = String(text ?? "");
  const parts: ReactNode[] = [];
  let pos = 0;
  for (const [a, b] of spans(s, words)) {
    parts.push(s.slice(pos, a), <mark key={a}>{s.slice(a, b)}</mark>);
    pos = b;
  }
  parts.push(s.slice(pos));
  return <>{parts}</>;
}

/** 위치 표시줄: 홈 › 건강기능식품 › 제품 검색. 마지막(지금 화면)을 뺀 나머지는 누르면 그 화면으로. */
export function Crumb({ parts }: { parts: [string, string | null][] }) {
  return (
    <nav className="crumb" aria-label="위치">
      {parts.map(([label, to], i) => (
        <span key={label + i}>
          {i > 0 && <span className="sep">›</span>}
          {to && i < parts.length - 1 ? <Link to={to}>{label}</Link> : <b>{label}</b>}
        </span>
      ))}
    </nav>
  );
}

export type CardItem = { title: string; desc: string; to: string };

/** 메뉴 카드: 모두 같은 높이, '열기'는 맨 아래 */
export function Cards({ items }: { items: CardItem[] }) {
  return (
    <div className="cards">
      {items.map((c) => (
        <Link key={c.to} to={c.to} className="card">
          <h4>{c.title}</h4>
          <p>{c.desc}</p>
          <span className="open">열기 →</span>
        </Link>
      ))}
    </div>
  );
}

/** 서버에서 받아 오기: [값, 오류, 받는 중인지]. deps가 바뀌면 다시 받는다 (늦게 온 옛 답은 버린다). */
export function useAsync<T>(fn: () => Promise<T> | null, deps: unknown[]): [T | null, string, boolean] {
  const [state, setState] = useState<{ value: T | null; error: string; loading: boolean }>({
    value: null,
    error: "",
    loading: false,
  });
  useEffect(() => {
    let alive = true;
    const p = fn();
    if (!p) {
      setState({ value: null, error: "", loading: false });
      return;
    }
    setState((s) => ({ value: s.value, error: "", loading: true }));
    p.then(
      (value) => alive && setState({ value, error: "", loading: false }),
      (e: Error) => alive && setState({ value: null, error: e.message, loading: false }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return [state.value, state.error, state.loading];
}

export function Spinner({ text }: { text: string }) {
  return (
    <div className="spinner">
      <span className="dot" />
      {text}
    </div>
  );
}

export const groupPath = (meta: Meta, group: string) => `/${meta.groups[group]}`;
