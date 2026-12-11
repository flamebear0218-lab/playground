// 홈: 로고 → 통합검색(+AI 답변) → 결과 → 메뉴 묶음 카드 → 데이터 현황(맨 아래)
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, condQuery, goPath, type AiAnswer, type HomeResult, type Stats } from "../api";
import { fmtDate, looksLikeQuestion } from "../lib";
import { Cards, Mark, Spinner, groupPath, useAsync, useMe, useMeta } from "../components/ui";
import { SearchBox } from "../components/SearchBox";

export function Home() {
  const meta = useMeta();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [draft, setDraft] = useState(q);
  useEffect(() => setDraft(q), [q]);
  const submit = (v: string) => {
    setDraft(v);
    setParams(v.trim() ? { q: v } : {});
  };

  const groups: Record<string, string[]> = {};
  for (const [t, tab] of Object.entries(meta.tabs)) (groups[tab.group] ??= []).push(t);

  return (
    <div className="page home">
      <img src="/logo_light.png" alt="FromSon" className="homelogo" />
      <div className="box search-box">
        <b>통합검색</b>
        <div className="cond">
          <div className="grow">
            <SearchBox
              value={q}
              label="통합검색"
              placeholder="원료·제품명·업소명, 또는 문장으로 질문 (예: 비타민D 1일 섭취량이 얼마야?)"
              vocab={meta.vocab.home ? { name: "home", version: meta.vocab.home } : null}
              autoFocus={!q}
              onChange={setDraft}
              onSubmit={submit}
            />
          </div>
          <button className="btn primary" onClick={() => submit(draft)}>
            검색
          </button>
        </div>
      </div>

      {q.replace(/[ ,]/g, "") && (
        <>
          {meta.ai_on && <AiBox key={q} q={q} />}
          <HomeResults q={q} />
        </>
      )}

      {Object.entries(groups).map(([g, tables]) => (
        <div key={g}>
          <h3 className="grp">
            <Link to={groupPath(meta, g)}>{g}</Link>
          </h3>
          <Cards items={tables.map((t) => ({ title: meta.tabs[t].title, desc: meta.tabs[t].desc, to: `/${t}` }))} />
        </div>
      ))}

      <StatsRow />
    </div>
  );
}

function HomeResults({ q }: { q: string }) {
  const meta = useMeta();
  const [res, error] = useAsync<HomeResult>(() => api.home(q), [q]);
  if (error) return <div className="alert error">{error}</div>;
  if (!res || res.q !== q.trim()) return <Spinner text="찾는 중…" />;
  return (
    <div className="home-results">
      {res.is_question && res.search_q !== res.q && (
        <p className="caption">
          아래 검색 결과는 질문에서 뽑은 말 <b>{res.search_q}</b>(으)로 찾았어요.
        </p>
      )}
      {res.groups.map((g) => {
        const tab = meta.tabs[g.table];
        if (g.status !== "ok") {
          return (
            <p key={g.table} className="caption">
              {g.name}: 데이터를 준비하고 있어요.
            </p>
          );
        }
        const cols = Object.entries(tab.list);
        return (
          <div key={g.table} className="box">
            <div className="box-head">
              <span>
                <b>{g.name}</b> <span className="muted">{g.total!.toLocaleString()}건</span>
              </span>
              {g.total! > 0 && (
                <Link className="btn small" to={`/${g.table}?${condQuery([{ f: "전체", q: res.search_q! }])}`}>
                  모두 보기 →
                </Link>
              )}
            </div>
            {g.rows!.length > 0 && (
              <div className="table-wrap free">
                <table className="grid">
                  <thead>
                    <tr>
                      {cols.map(([c, lab]) => (
                        <th key={c}>{lab}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {g.rows!.map((r) => (
                      <tr key={r._id}>
                        {cols.map(([c]) => (
                          <td key={c} className={c === "permit_date" ? "nowrap" : ""}>
                            <Mark text={c === "permit_date" ? fmtDate(r[c]) : r[c]} words={g.words!} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

/** AI 답변 칸. 문장으로 물으면 바로, 단어만이면 버튼을 눌러야 묻는다 (비용 절약). */
function AiBox({ q }: { q: string }) {
  const [asked, setAsked] = useState(looksLikeQuestion(q));
  const [detail, setDetail] = useState(false);
  const [ans, error] = useAsync<AiAnswer>(() => (asked ? api.ai(q, false) : null), [asked]);
  const [dans, derror] = useAsync<AiAnswer>(() => (detail ? api.ai(q, true) : null), [detail]);

  return (
    <div className="box aibox">
      <div className="box-head">
        <span>
          <b>AI 답변</b> <span className="tag">식품안전나라 자료 안에서만 답해요 · 참고용</span>
        </span>
        {!asked && (
          <button className="btn small" onClick={() => setAsked(true)}>
            AI에게 묻기
          </button>
        )}
      </div>
      {!asked ? (
        <p className="caption">문장으로 물어보면(예: 비타민D 1일 섭취량이 얼마야?) 바로 AI가 답해요.</p>
      ) : error ? (
        <div className="alert error">{error}</div>
      ) : !ans ? (
        <Spinner text="근거를 찾고 답을 만드는 중…" />
      ) : (
        <>
          <Answer ans={ans} kind="fast" />
          {["answer", "not_in_data", "unclear"].includes(ans.status) &&
            ans.used.length > 0 &&
            (!detail ? (
              <button
                className="btn"
                title="더 똑똑한 AI가 조건·예외까지 단계별로 따져 답해요. 시간이 조금 더 걸려요."
                onClick={() => setDetail(true)}
              >
                AI에게 더 자세하게 묻기 ({ans.detail_name})
              </button>
            ) : (
              <div className="box aidetail">
                <b>자세한 답변</b> <span className="tag">단계별로 따져 본 답 · 참고용</span>
                {derror ? (
                  <div className="alert error">{derror}</div>
                ) : !dans ? (
                  <Spinner text="자세히 따져 보는 중… (10~40초)" />
                ) : (
                  <Answer ans={dans} kind="detail" />
                )}
              </div>
            ))}
        </>
      )}
    </div>
  );
}

function Answer({ ans, kind }: { ans: AiAnswer; kind: "fast" | "detail" }) {
  const nav = useNavigate();
  const me = useMe();
  const normal = ["answer", "not_in_data", "unclear"].includes(ans.status);
  const bits: string[] = [];
  if (ans.terms.length && kind === "fast") bits.push("찾은 말: " + ans.terms.join(", "));
  if (ans.cached) bits.push("저장해 둔 답 (다시 묻지 않아 비용 0원)");
  if (ans.left !== null) bits.push(`오늘 남은 ${kind === "detail" ? "자세한 " : ""}AI 질문 ${ans.left}회`);
  if (me.role === "admin" && ans.cost)
    bits.push(
      `${ans.cost.model} · 이번 질문 약 ${ans.cost.won}원 (입력 ${ans.cost.input.toLocaleString()} · 출력 ${ans.cost.output.toLocaleString()} 토큰)`,
    );
  return (
    <div className="answer">
      {normal ? (
        <>
          <div className="text">{ans.text}</div>
          {ans.status !== "answer" && ans.note && !ans.text.includes(ans.note) && <p className="caption">{ans.note}</p>}
        </>
      ) : (
        <div className="alert info">{ans.text}</div>
      )}
      {ans.used.length > 0 && (
        <>
          <div className="src">근거</div>
          {ans.used.map((e, i) => (
            <div className="evidence" key={i}>
              <span>
                <span className="kind">{e.kind}</span> {e.title}
              </span>
              <button className="btn small" onClick={() => nav(goPath(e.go))}>
                열기
              </button>
            </div>
          ))}
        </>
      )}
      <p className="caption">{bits.join(" · ")}</p>
    </div>
  );
}

function StatsRow() {
  const [s] = useAsync<Stats>(() => api.stats(), []);
  if (!s) return null;
  return (
    <div className="stats">
      <div className="kpis">
        {s.kpis.map((k) => (
          <div className="kpi" key={k.label}>
            <div className="n">{k.n === null ? "준비 중" : k.n.toLocaleString()}</div>
            <div className="l">{k.label}</div>
          </div>
        ))}
      </div>
      {s.food_stale_days !== null && s.food_stale_days >= 5 && (
        <div className="alert warn">
          일반식품 자동 갱신이 {s.food_stale_days}일째 멈춰 있어요. 7일을 넘기면 CSV로 다시 만들어야 해요 (GitHub →
          Actions → '일반식품 갱신' 확인).
        </div>
      )}
      <p className="caption">
        갱신: 건강기능식품 {s.built_at} (매주 월요일 새벽 3시) · 일반식품 {s.food_through ?? "-"} (매주 월·목 새벽
        3시)
      </p>
    </div>
  );
}

