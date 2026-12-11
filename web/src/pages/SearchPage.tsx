// 검색 화면 (건강기능식품 제품·고시형 원료·인정 원료·개별인정형·일반식품)
// 검색 조건은 주소(링크)에 담긴다: /products?f=원재료&q=홍삼&f=기능성&q=피로 → 링크를 보내면 같은 검색이 열린다.
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, goPath, type Detail, type Go, type Row, type SearchResult } from "../api";
import { fmtDate } from "../lib";
import { Crumb, Mark, Spinner, groupPath, useAsync, useMeta } from "../components/ui";
import { SearchBox } from "../components/SearchBox";

type Cond = { f: string; q: string };

const DATE_COLS = new Set(["permit_date"]);
const cell = (col: string, v: unknown) => (DATE_COLS.has(col) ? fmtDate(v) : String(v ?? ""));

export function SearchPage({ table }: { table: string }) {
  const meta = useMeta();
  const tab = meta.tabs[table];
  const [params, setParams] = useSearchParams();

  const rows: Cond[] = useMemo(() => {
    const fs = params.getAll("f");
    const qs = params.getAll("q");
    const out = qs.map((q, i) => ({ f: tab.fields.includes(fs[i]) ? fs[i] : "전체", q }));
    return out.length ? out : [{ f: "전체", q: "" }];
  }, [params, tab]);

  const setRows = (next: Cond[], replace = false) => {
    const p = new URLSearchParams();
    for (const c of next) {
      p.append("f", c.f);
      p.append("q", c.q);
    }
    // 조건이 하나뿐이고 비어 있으면 주소를 깨끗하게
    const empty = next.length === 1 && !next[0].q && next[0].f === "전체";
    setParams(empty ? new URLSearchParams() : p, { replace });
  };
  const update = (i: number, c: Partial<Cond>, replace = false) =>
    setRows(
      rows.map((r, j) => (j === i ? { ...r, ...c } : r)),
      replace,
    );

  const active = rows.filter((r) => r.q.replace(/[ ,]/g, ""));
  const key = JSON.stringify(active);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <Crumb parts={[["홈", "/"], [tab.group, groupPath(meta, tab.group)], [tab.title, null]]} />
          <h2>{tab.title}</h2>
          <p className="caption">{tab.desc}</p>
        </div>
        <button className="btn" onClick={() => setRows([{ f: "전체", q: "" }])}>
          ↺ 초기화
        </button>
      </div>

      <div className="conds">
        {rows.map((r, i) => {
          const vname = tab.vocab[r.f];
          const vver = vname ? meta.vocab[vname] : undefined;
          return (
            <div className="cond" key={i}>
              <label>
                {i === 0 && <span className="lab">기준</span>}
                <select value={r.f} onChange={(e) => update(i, { f: e.target.value })}>
                  {tab.fields.map((f) => (
                    <option key={f}>{f}</option>
                  ))}
                </select>
              </label>
              <div className="grow">
                {i === 0 && <span className="lab">검색어</span>}
                <SearchBox
                  value={r.q}
                  vocab={vname && vver ? { name: vname, version: vver } : null}
                  placeholder={i === 0 ? "쉼표로 여러 단어 (모두 들어간 것)" : ""}
                  autoFocus={i === 0 && !r.q}
                  onSubmit={(v) => v !== r.q && update(i, { q: v })}
                />
              </div>
              {rows.length > 1 && (
                <button className="btn small" onClick={() => setRows(rows.filter((_, j) => j !== i))}>
                  빼기
                </button>
              )}
            </div>
          );
        })}
        <button className="btn ghost" onClick={() => setRows([...rows, { f: "전체", q: "" }])}>
          ＋ 조건 추가
        </button>
      </div>

      {active.length > 0 && <Results key={key} table={table} conds={active} />}
    </div>
  );
}

function Results({ table, conds }: { table: string; conds: Cond[] }) {
  const meta = useMeta();
  const tab = meta.tabs[table];
  const [tick, setTick] = useState(0);
  const [res, error, loading] = useAsync<SearchResult>(() => api.search(table, conds), [tick]);
  const [sel, setSel] = useState<number[]>([]);

  // 일반식품 파일을 받는 중이면 3초마다 다시 본다
  useEffect(() => {
    if (res?.status !== "loading") return;
    const t = setTimeout(() => setTick((x) => x + 1), 3000);
    return () => clearTimeout(t);
  }, [res]);

  if (error) return <div className="alert error">{error}</div>;
  if (!res || (loading && res.status !== "loading")) return <Spinner text="찾는 중…" />;
  if (res.status === "loading") {
    return (
      <div className="alert info">
        {res.status === "loading" && res.error
          ? "일반식품 데이터를 받지 못했어요. 잠시 뒤 새로고침해 주세요."
          : "일반식품 109만 건을 준비하고 있어요. 서버가 켜진 뒤 처음 한 번만, 1~2분 걸려요. 다른 메뉴는 그대로 쓸 수 있어요."}
        <progress value={res.progress} max={1} />
      </div>
    );
  }
  if (res.status !== "ok") return null;

  const all: Row[] = [...res.rows, ...res.partial];
  const pct = res.total_all ? ((res.total / res.total_all) * 100).toFixed(1) : "0";
  const toggle = (id: number) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const cols = Object.entries(tab.list);

  return (
    <div className="results">
      <p>
        전체 {res.total_all.toLocaleString()}건 중 <b>{res.total.toLocaleString()}건</b> 찾았어요 ({pct}%)
        {res.total > res.limit && ` — 최근 ${res.limit.toLocaleString()}건만 보여요. 조건을 더 넣어 좁혀 보세요.`}
      </p>
      {res.terms.length > 0 && (
        <p className="caption">
          찾은 말:{" "}
          {res.terms
            .map((t) => `[${t.label}] ${t.text}` + (t.alts.length > 1 ? ` (+${t.alts.slice(1).join(", ")})` : ""))
            .join(" · ")}
        </p>
      )}
      {!all.length ? (
        <div className="alert info">결과가 없어요. 검색어를 줄이거나, 다른 기준으로 찾아보세요.</div>
      ) : (
        <>
          {res.partial.length > 0 && (
            <div className="alert warn">
              모든 단어가 맞는 결과가 적어서, 단어 {res.need}개 이상 맞는 결과 {res.partial.length}건을 아래에
              더했어요 ('맞은 단어' 칸).
            </div>
          )}
          <div className="table-wrap">
            <table className="grid">
              <thead>
                <tr>
                  <th className="chk" />
                  {cols.map(([c, lab]) => (
                    <th key={c}>{lab}</th>
                  ))}
                  {res.partial.length > 0 && <th>맞은 단어</th>}
                </tr>
              </thead>
              <tbody>
                {all.map((r) => (
                  <tr
                    key={r._id}
                    className={sel.includes(r._id) ? "on" : ""}
                    onClick={() => setSel((s) => (s.length === 1 && s[0] === r._id ? [] : [r._id]))}
                  >
                    <td className="chk" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label="고르기"
                        checked={sel.includes(r._id)}
                        onChange={() => toggle(r._id)}
                      />
                    </td>
                    {cols.map(([c]) => (
                      <td key={c} className={DATE_COLS.has(c) ? "nowrap" : ""}>
                        <Mark text={cell(c, r[c])} words={res.words} />
                      </td>
                    ))}
                    {res.partial.length > 0 && <td>{r._matched ? `${r._matched}/${res.terms.length}` : ""}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row-actions">
            <a className="btn small" href={api.exportUrl(table, conds)}>
              ⬇ 목록 내려받기 (CSV·엑셀용)
            </a>
            <span className="caption">
              줄을 누르면 아래에 자세한 내용이, 왼쪽 칸을 2~3개 고르면 나란히 비교가 나와요.
            </span>
          </div>
          {sel.length === 1 && (
            <div className="panel">
              <DetailView table={table} id={sel[0]} words={res.words} />
            </div>
          )}
          {sel.length > 1 && (
            <div className="panel">
              {sel.length > meta.compare_max && (
                <p className="caption">
                  비교는 {meta.compare_max}개까지예요. 먼저 고른 {meta.compare_max}개만 보여요.
                </p>
              )}
              <Compare table={table} ids={sel.slice(0, meta.compare_max)} words={res.words} />
            </div>
          )}
        </>
      )}
    </div>
  );
}

function useGo() {
  const nav = useNavigate();
  return (go: Go) => {
    nav(goPath(go));
    window.scrollTo({ top: 0 });
  };
}

export function DetailView({ table, id, words }: { table: string; id: number; words: string[] }) {
  const meta = useMeta();
  const tab = meta.tabs[table];
  const go = useGo();
  const [d, error] = useAsync<Detail>(() => api.detail(table, id), [table, id]);
  if (error) return <div className="alert error">{error}</div>;
  if (!d || d.row._id !== id) return <Spinner text="불러오는 중…" />;
  const r = d.row;
  return (
    <div className="detail">
      <h3>
        <Mark text={r[tab.title_col]} words={words} />
      </h3>
      {d.company_go && (
        <button className="btn small" onClick={() => go(d.company_go!)}>
          🏢 {String(r.company)} — 이 업소 제품 전체 보기
        </button>
      )}
      <p className="caption">
        {Object.entries(tab.meta)
          .map(([c, lab]) => `${lab} ${cell(c, r[c]) || "-"}`)
          .join(" · ")}
      </p>

      {d.raw_info.length > 0 && (
        <details className="rawinfo" open>
          <summary>🧪 기능성 원료 정보 ({d.raw_info.length}종)</summary>
          {d.raw_info.map((x, i) => (
            <div className="rawline" key={i}>
              <div>
                <b>{x.raw}</b>
                {x.note && <span className="muted"> · {x.note}</span>}
                {x.lines.map((l, j) => (
                  <div key={j}>
                    <span className="muted">[{l.kind}]</span> {l.functionality}
                    {l.intake && <span className="muted"> · 1일 {l.intake}</span>}
                  </div>
                ))}
              </div>
              <button className="btn small" onClick={() => go(x.go)}>
                {x.go_label}
              </button>
            </div>
          ))}
        </details>
      )}

      {d.users &&
        (d.users.go ? (
          <button className="btn small" onClick={() => go(d.users!.go!)}>
            📦 {d.users.label}
          </button>
        ) : (
          <p className="caption">{d.users.label}</p>
        ))}

      {Object.entries(tab.body).map(([c, lab]) =>
        r[c] ? (
          <section key={c}>
            <h5>{lab}</h5>
            <div className="text">
              <Mark text={r[c]} words={words} />
            </div>
          </section>
        ) : null,
      )}

      {d.specs.length > 0 && (
        <section>
          <h5>
            기준·규격 <span className="muted">(건강기능식품공전 · {d.specs.length}항목)</span>
          </h5>
          <table className="cmp">
            <thead>
              <tr>
                <th style={{ width: "22%" }}>시험 항목</th>
                <th>기준·규격</th>
                <th style={{ width: "9%" }}>단위</th>
                <th style={{ width: "22%" }}>출처</th>
              </tr>
            </thead>
            <tbody>
              {d.specs.map((s, i) => (
                <tr key={i}>
                  <td>
                    <Mark text={s.test_item} words={words} />
                  </td>
                  <td>
                    <Mark text={s.spec || "-"} words={words} />
                  </td>
                  <td>{s.unit}</td>
                  <td>{s.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}

function Compare({ table, ids, words }: { table: string; ids: number[]; words: string[] }) {
  const meta = useMeta();
  const tab = meta.tabs[table];
  const go = useGo();
  const [ds, error] = useAsync<Detail[]>(() => Promise.all(ids.map((id) => api.detail(table, id))), [ids.join(",")]);
  if (error) return <div className="alert error">{error}</div>;
  if (!ds || ds.length !== ids.length) return <Spinner text="불러오는 중…" />;
  const fields: Record<string, string> = {
    ...(table !== "individual" ? { company: "업소명" } : {}),
    ...tab.meta,
    ...tab.body,
  };
  return (
    <div className="compare">
      <div className="table-wrap free">
        <table className="cmp">
          <thead>
            <tr>
              <th style={{ width: "9rem" }} />
              {ds.map((d) => (
                <th key={String(d.row._id)}>
                  <Mark text={d.row[tab.title_col]} words={words} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Object.entries(fields)
              .filter(([c]) => ds.some((d) => d.row[c]))
              .map(([c, lab]) => (
                <tr key={c}>
                  <td className="k">{lab}</td>
                  {ds.map((d) => (
                    <td key={String(d.row._id)}>
                      <Mark text={cell(c, d.row[c]) || "-"} words={words} />
                    </td>
                  ))}
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      <div className="row-actions">
        {ds.map(
          (d, i) =>
            d.company_go &&
            ds.findIndex((x) => x.row.company === d.row.company) === i && (
              <button key={String(d.row._id)} className="btn small" onClick={() => go(d.company_go!)}>
                🏢 {String(d.row.company)} 제품 전체
              </button>
            ),
        )}
      </div>
    </div>
  );
}
