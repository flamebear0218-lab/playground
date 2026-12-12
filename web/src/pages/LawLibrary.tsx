// 법령 > 자료실: 모은 법령·고시·해석·안내서 목록. 종류 탭 + 제목/내용 검색 + 쪽 넘기기 (조건은 주소에 남아 뒤로 가기·공유 가능)
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type LawLibrary } from "../api";
import { Spinner, useAsync } from "../components/ui";

const FIELDS: [string, string][] = [
  ["title", "제목"],
  ["text", "내용"],
  ["all", "제목+내용"],
];
const SIZES = ["10", "20", "50"];

export function LawLibraryPage() {
  const [params, setParams] = useSearchParams();
  const kind = params.get("kind") ?? "";
  const field = params.get("field") ?? "title";
  const q = params.get("q") ?? "";
  const page = Number(params.get("page") ?? "1") || 1;
  const size = params.get("size") ?? "20";
  const [draft, setDraft] = useState(q);
  const [draftField, setDraftField] = useState(field);
  useEffect(() => setDraft(q), [q]);
  useEffect(() => setDraftField(field), [field]);

  const go = (ch: Record<string, string | number>) => {
    const next: Record<string, string> = { kind, field, q, page: String(page), size };
    for (const [k, v] of Object.entries(ch)) next[k] = String(v);
    if (!("page" in ch)) next.page = "1"; // 조건이 바뀌면 첫 쪽부터
    for (const k of Object.keys(next)) {
      const dflt = { field: "title", page: "1", size: "20" }[k] ?? "";
      if (next[k] === dflt) delete next[k];
    }
    setParams(next);
    window.scrollTo(0, 0);
  };

  const [data, error] = useAsync<LawLibrary>(
    () => api.lawLibrary({ kind, field, q, page: String(page), size }),
    [kind, field, q, page, size],
  );

  return (
    <div className="page law lib">
      <h2>자료실</h2>
      <p className="caption">FromSON이 모은 식품 법령·고시·해석·안내서예요. 제목을 누르면 전문을 볼 수 있어요.</p>
      <div className="lib-top">
        <div className="lib-kinds" role="tablist">
          <button className={"btn small" + (kind === "" ? " on" : "")} onClick={() => go({ kind: "" })}>
            전체{data && ` ${data.all.toLocaleString()}`}
          </button>
          {data?.kinds.map((k) => (
            <button key={k.kind} className={"btn small" + (kind === k.kind ? " on" : "")} onClick={() => go({ kind: k.kind })}>
              {k.name} {k.n.toLocaleString()}
            </button>
          ))}
        </div>
        <form
          className="lib-search"
          onSubmit={(e) => {
            e.preventDefault();
            go({ q: draft.trim(), field: draftField });
          }}
        >
          <select aria-label="검색 기준" value={draftField} onChange={(e) => setDraftField(e.target.value)}>
            {FIELDS.map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </select>
          <input aria-label="자료실 검색어" placeholder="검색어" value={draft} onChange={(e) => setDraft(e.target.value)} />
          <button className="btn primary" type="submit">
            검색
          </button>
        </form>
      </div>
      {error && <div className="alert error">{error}</div>}
      {!data && !error && <Spinner text="목록을 여는 중…" />}
      {data && (
        <>
          <div className="lib-head caption">
            <span>
              {q ? `'${q}' ` : ""}
              {data.total.toLocaleString()}건 · {data.page}/{data.pages}쪽
            </span>
            <label>
              한 쪽에{" "}
              <select aria-label="한 쪽에 보일 수" value={size} onChange={(e) => go({ size: e.target.value })}>
                {SIZES.map((s) => (
                  <option key={s} value={s}>
                    {s}개
                  </option>
                ))}
              </select>
            </label>
          </div>
          {data.items.length === 0 ? (
            <p className="caption">찾은 자료가 없어요.</p>
          ) : (
            <ol className="lib-list" start={(data.page - 1) * data.size + 1}>
              {data.items.map((it) => (
                <li key={it.key}>
                  <span className="kind">{it.kind_name}</span>
                  <Link to={`/law/doc?key=${encodeURIComponent(it.key)}`}>{it.title || "(제목 없음)"}</Link>
                  <span className="caption">
                    {[it.sub, it.number, it.date, it.org].filter(Boolean).join(" · ")}
                  </span>
                </li>
              ))}
            </ol>
          )}
          <Pager page={data.page} pages={data.pages} go={(p) => go({ page: p })} />
        </>
      )}
    </div>
  );
}

export function pageNumbers(page: number, pages: number, span = 10): number[] {
  // 지금 쪽이 들어 있는 10쪽 묶음 (1~10, 11~20 …)
  const start = Math.floor((page - 1) / span) * span + 1;
  const end = Math.min(pages, start + span - 1);
  return Array.from({ length: Math.max(0, end - start + 1) }, (_, i) => start + i);
}

function Pager({ page, pages, go }: { page: number; pages: number; go: (p: number) => void }) {
  if (pages <= 1) return null;
  const nums = pageNumbers(page, pages);
  return (
    <nav className="pager" aria-label="쪽 넘기기">
      <button className="btn small" disabled={page <= 1} onClick={() => go(1)} aria-label="첫 쪽">
        «
      </button>
      <button className="btn small" disabled={page <= 1} onClick={() => go(page - 1)} aria-label="앞 쪽">
        ‹
      </button>
      {nums.map((n) => (
        <button key={n} className={"btn small" + (n === page ? " on" : "")} onClick={() => go(n)} aria-current={n === page}>
          {n}
        </button>
      ))}
      <button className="btn small" disabled={page >= pages} onClick={() => go(page + 1)} aria-label="다음 쪽">
        ›
      </button>
      <button className="btn small" disabled={page >= pages} onClick={() => go(pages)} aria-label="끝 쪽">
        »
      </button>
    </nav>
  );
}
