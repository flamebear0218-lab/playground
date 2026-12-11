// 법령 질의: 질문 → AI 답(근거 조문·원문 주소) + 아래에 무료 검색 결과(조문·고시·해석·안내서 조각)
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type LawAnswer, type LawSearch, type LawSource } from "../api";
import { Mark, Spinner, useAsync, useMe, useMeta } from "../components/ui";

const EXAMPLES = ["식품 품목제조보고는 언제까지 해야 하나요?", "알레르기 유발물질 표시 대상 원재료는?", "자가품질검사 주기는?"];

export function LawPage() {
  const meta = useMeta();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [draft, setDraft] = useState(q);
  useEffect(() => setDraft(q), [q]);
  const submit = (v: string) => setParams(v.trim() ? { q: v.trim() } : {});

  return (
    <div className="page law">
      <h2>법령 질의</h2>
      <div className="box search-box">
        <form
          className="cond"
          onSubmit={(e) => {
            e.preventDefault();
            submit(draft);
          }}
        >
          <input
            className="grow"
            value={draft}
            autoFocus={!q}
            aria-label="법령 질문"
            onChange={(e) => setDraft(e.target.value)}
          />
          <button className="btn primary" type="submit">
            묻기
          </button>
        </form>
        {!q && (
          <p className="caption">
            예:{" "}
            {EXAMPLES.map((x) => (
              <button key={x} className="btn small link" onClick={() => submit(x)}>
                {x}
              </button>
            ))}
          </p>
        )}
      </div>
      {q && (
        <>
          {meta.law_ai_on && <LawAiBox key={q} q={q} />}
          <LawResults key={"r" + q} q={q} />
        </>
      )}
      <p className="caption">
        자료: 법제처 국가법령정보(법령·고시·법령해석), 식품의약품안전처(안내서·지침), 식품안전나라(법령 유권해석). 참고용이며, 실제
        판단은 원문과 담당 기관에 확인하세요.
      </p>
    </div>
  );
}

function LawAiBox({ q }: { q: string }) {
  const [detail, setDetail] = useState(false);
  const [ans, error] = useAsync<LawAnswer>(() => api.lawAsk(q, false), []);
  const [dans, derror] = useAsync<LawAnswer>(() => (detail ? api.lawAsk(q, true) : null), [detail]);
  return (
    <div className="box aibox">
      <div className="box-head">
        <span>
          <b>AI 답변</b> <span className="tag">모은 법령·고시·해석 안에서만 답해요 · 참고용</span>
        </span>
      </div>
      {error ? (
        <div className="alert error">{error}</div>
      ) : !ans ? (
        <Spinner text="근거 조문을 찾고 답을 만드는 중…" />
      ) : (
        <>
          <LawAnswerView ans={ans} kind="fast" />
          {["answer", "not_in_data", "unclear"].includes(ans.status) &&
            ans.used.length > 0 &&
            (!detail ? (
              <button className="btn" onClick={() => setDetail(true)}>
                AI에게 더 자세하게 묻기 ({ans.detail_name})
              </button>
            ) : (
              <div className="box aidetail">
                <b>자세한 답변</b> <span className="tag">조건·예외까지 따져 본 답 · 참고용</span>
                {derror ? (
                  <div className="alert error">{derror}</div>
                ) : !dans ? (
                  <Spinner text="자세히 따져 보는 중… (10~40초)" />
                ) : (
                  <LawAnswerView ans={dans} kind="detail" />
                )}
              </div>
            ))}
        </>
      )}
    </div>
  );
}

function SourceLine({ s }: { s: LawSource }) {
  return (
    <span>
      <span className="kind">{s.kind}</span> {s.title} <b>{s.label}</b>
      {s.date && <span className="caption"> ({s.date})</span>}
    </span>
  );
}

function OpenLink({ url }: { url: string }) {
  if (!url) return null;
  return (
    <a className="btn small" href={url} target="_blank" rel="noreferrer">
      원문
    </a>
  );
}

export function LawAnswerView({ ans, kind }: { ans: LawAnswer; kind: "fast" | "detail" }) {
  const me = useMe();
  const normal = ["answer", "not_in_data", "unclear"].includes(ans.status);
  const bits: string[] = [];
  if (ans.terms.length && kind === "fast") bits.push("찾은 말: " + ans.terms.join(", "));
  if (ans.cached) bits.push("저장해 둔 답 (다시 묻지 않아 비용 0원)");
  if (ans.left !== null) bits.push(`오늘 남은 AI 질문 ${ans.left}회`);
  if (me.role === "admin" && ans.cost)
    bits.push(`${ans.cost.model} · 이번 질문 약 ${ans.cost.won}원 (입력 ${ans.cost.input.toLocaleString()} · 출력 ${ans.cost.output.toLocaleString()} 토큰)`);
  return (
    <div className="answer">
      {normal ? <div className="text">{ans.text}</div> : <div className="alert info">{ans.text}</div>}
      {ans.used.length > 0 && (
        <>
          <div className="src">근거</div>
          {ans.used.map((s, i) => (
            <div className="evidence" key={i}>
              <SourceLine s={s} />
              <OpenLink url={s.url} />
            </div>
          ))}
        </>
      )}
      <p className="caption">{bits.join(" · ")}</p>
    </div>
  );
}

function LawResults({ q }: { q: string }) {
  const [r, error] = useAsync<LawSearch>(() => api.lawSearch(q), []);
  if (error) return <div className="alert error">{error}</div>;
  if (!r) return <Spinner text="찾는 중…" />;
  if (!r.ready) return <div className="alert info">법령 자료를 모으는 중이에요. 잠시 뒤 다시 해 주세요.</div>;
  return (
    <div className="box">
      <div className="box-head">
        <b>찾은 자료 {r.hits.length}건</b> <span className="tag">AI 없이 찾은 결과 · 무료</span>
      </div>
      {r.hits.length === 0 && <p className="caption">맞는 자료가 없어요. 법령 용어로 바꿔 물어봐 주세요.</p>}
      {r.hits.map((h, i) => (
        <div className="law-hit" key={i}>
          <div className="evidence">
            <SourceLine s={h} />
            <OpenLink url={h.url} />
          </div>
          <p className="snippet">
            <Mark text={h.text} words={r.terms} />
          </p>
        </div>
      ))}
    </div>
  );
}
