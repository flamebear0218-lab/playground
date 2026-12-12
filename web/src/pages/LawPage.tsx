// 법령 질의: 질문 → AI 답(근거 조문·원문/전문) + 이어서 묻기 + 아래에 무료 검색 결과
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type LawAnswer, type LawDoc, type LawSearch, type LawSource, type LawTurn } from "../api";
import { Mark, Spinner, useAsync, useMe, useMeta } from "../components/ui";

const EXAMPLES = ["식품 품목제조보고는 언제까지 해야 하나요?", "알레르기 유발물질 표시 대상 원재료는?", "자가품질검사 주기는?"];
const NOTE =
  "자료: 법제처 국가법령정보(법령·고시·법령해석), 식품의약품안전처(안내서·지침), 식품안전나라(법령 유권해석). 참고용이며, 실제 판단은 원문과 담당 기관에 확인하세요.";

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
            placeholder="예: 품목제조보고는 언제까지?"
            onChange={(e) => setDraft(e.target.value)}
          />
          <button className="btn primary" type="submit">
            묻기
          </button>
        </form>
        {!q && (
          <p className="caption examples">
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
      <p className="caption">{NOTE}</p>
    </div>
  );
}

/** 복사: 버튼을 누르면 글을 클립보드에 담고 잠깐 '복사됨'을 보여 준다. */
function CopyButton({ text, label }: { text: () => string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      className="btn small"
      onClick={() =>
        navigator.clipboard?.writeText(text()).then(
          () => {
            setDone(true);
            setTimeout(() => setDone(false), 1500);
          },
          () => {},
        )
      }
    >
      {done ? "복사됨 ✓" : label}
    </button>
  );
}

/** 답 + 근거 목록을 메신저·보고서에 붙여 넣기 좋은 글로 */
export function answerText(q: string, ans: LawAnswer): string {
  const src = ans.used.map((s) => `- ${s.title} ${s.label}${s.date ? ` (${s.date})` : ""}${s.url ? ` ${s.url}` : ""}`);
  return [`Q. ${q}`, `A. ${ans.text}`, src.length ? "\n근거\n" + src.join("\n") : "", "\n(FromSON 법령 질의 · 참고용)"]
    .filter(Boolean)
    .join("\n");
}

type Turn = { q: string; detail?: boolean };

function LawAiBox({ q }: { q: string }) {
  // 대화: 첫 질문 + 이어서 물은 것들. 이어서 물을 때는 앞 질문·답을 함께 보낸다 (질문 1번에 2~4원)
  const [turns, setTurns] = useState<Turn[]>([{ q }]);
  const [answers, setAnswers] = useState<Record<number, LawAnswer>>({});
  const [follow, setFollow] = useState("");
  const last = turns.length - 1;
  const lastAns = answers[last];
  const canFollow = lastAns && ["answer", "not_in_data", "unclear"].includes(lastAns.status);
  // i번째 질문 앞의 대화 (자세한 답변 칸은 빼고, 최근 2턴). 답 번호는 원래 순서(j) 그대로
  const history = (i: number): LawTurn[] =>
    turns
      .map((t, j) => ({ t, j }))
      .slice(0, i)
      .filter(({ t }) => !t.detail)
      .map(({ t, j }) => ({ q: t.q, a: answers[j]?.text ?? "" }))
      .slice(-2);

  return (
    <div className="box aibox">
      <div className="box-head">
        <span>
          <b>AI 답변</b> <span className="tag">모은 법령·고시·해석 안에서만 답해요 · 참고용</span>
        </span>
        <CopyButton text={() => window.location.href} label="링크 복사" />
      </div>
      {turns.map((t, i) => (
        <TurnView
          key={i}
          q={t.q}
          detail={!!t.detail}
          prev={t.detail ? history(i - 1) : history(i)}
          showQ={i > 0}
          onAnswer={(a) => setAnswers((m) => (m[i] ? m : { ...m, [i]: a }))}
          onDetail={
            i === last && !t.detail ? () => setTurns((ts) => [...ts, { q: t.q, detail: true }]) : undefined
          }
        />
      ))}
      {canFollow && (
        <form
          className="cond follow"
          onSubmit={(e) => {
            e.preventDefault();
            if (!follow.trim()) return;
            setTurns((ts) => [...ts, { q: follow.trim() }]);
            setFollow("");
          }}
        >
          <input
            className="grow"
            value={follow}
            placeholder="이어서 묻기 (예: 그럼 축산물은요?)"
            aria-label="이어서 묻기"
            onChange={(e) => setFollow(e.target.value)}
          />
          <button className="btn" type="submit">
            이어서 묻기
          </button>
        </form>
      )}
    </div>
  );
}

function TurnView(props: {
  q: string;
  detail: boolean;
  prev: LawTurn[];
  showQ: boolean;
  onAnswer: (a: LawAnswer) => void;
  onDetail?: () => void;
}) {
  const { q, detail, prev, showQ, onAnswer, onDetail } = props;
  const [ans, error] = useAsync<LawAnswer>(() => api.lawAsk(q, detail, prev), []);
  useEffect(() => {
    if (ans) onAnswer(ans);
  }, [ans]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className={detail ? "box aidetail" : "turn"}>
      {detail && (
        <>
          <b>자세한 답변</b> <span className="tag">조건·예외까지 따져 본 답 · 참고용</span>
        </>
      )}
      {showQ && !detail && <div className="turn-q">Q. {q}</div>}
      {error ? (
        <div className="alert error">{error}</div>
      ) : !ans ? (
        <Spinner text={detail ? "자세히 따져 보는 중… (10~40초)" : "근거 조문을 찾고 답을 만드는 중…"} />
      ) : (
        <>
          <LawAnswerView ans={ans} q={q} kind={detail ? "detail" : "fast"} />
          {onDetail && ["answer", "not_in_data", "unclear"].includes(ans.status) && ans.used.length > 0 && (
            <button className="btn" onClick={onDetail}>
              AI에게 더 자세하게 묻기 ({ans.detail_name})
            </button>
          )}
        </>
      )}
    </div>
  );
}

function SourceLine({ s }: { s: LawSource }) {
  return (
    <span className="src-line">
      <span className="kind">{s.kind}</span> {s.title} <b>{s.label}</b>
      {s.date && <span className="caption"> ({s.date})</span>}
    </span>
  );
}

/** 근거 버튼: 전문(우리 사이트에 저장한 전문) + 원문(법제처·식약처 누리집, 있으면) */
function SourceButtons({ s }: { s: LawSource }) {
  return (
    <span className="src-btns">
      {s.key && (
        <Link className="btn small" to={`/law/doc?key=${encodeURIComponent(s.key)}`} target="_blank">
          전문
        </Link>
      )}
      {s.url && (
        <a className="btn small" href={s.url} target="_blank" rel="noreferrer">
          원문
        </a>
      )}
    </span>
  );
}

export function LawAnswerView({ ans, q, kind }: { ans: LawAnswer; q: string; kind: "fast" | "detail" }) {
  const me = useMe();
  const normal = ["answer", "not_in_data", "unclear"].includes(ans.status);
  const bits: string[] = [];
  if (ans.terms.length && kind === "fast") bits.push("찾은 말: " + ans.terms.join(", "));
  if (ans.cached) bits.push("저장해 둔 답 (다시 묻지 않아 비용 0원)");
  if (ans.left !== null) bits.push(`오늘 남은 AI 질문 ${ans.left}회`);
  if (me.role === "admin" && ans.cost)
    bits.push(
      `${ans.cost.model} · 이번 질문 약 ${ans.cost.won}원 (입력 ${ans.cost.input.toLocaleString()} · 출력 ${ans.cost.output.toLocaleString()} 토큰)`,
    );
  return (
    <div className="answer">
      {normal ? <div className="text">{ans.text}</div> : <div className="alert info">{ans.text}</div>}
      {ans.used.length > 0 && (
        <>
          <div className="src">근거</div>
          {ans.used.map((s, i) => (
            <div className="evidence" key={i}>
              <SourceLine s={s} />
              <SourceButtons s={s} />
            </div>
          ))}
        </>
      )}
      <div className="answer-foot">
        <p className="caption">{bits.join(" · ")}</p>
        {normal && <CopyButton text={() => answerText(q, ans)} label="답 복사" />}
      </div>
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
            <SourceButtons s={h} />
          </div>
          <p className="snippet">
            <Mark text={h.text} words={r.terms} />
          </p>
        </div>
      ))}
    </div>
  );
}

/** 전문 보기: 저장해 둔 조문·해석·첨부 글자 전체 (원문 주소가 없는 식약처 법령해석 등도) */
export function LawDocPage() {
  const [params] = useSearchParams();
  const key = params.get("key") ?? "";
  const [d, error] = useAsync<LawDoc>(() => (key ? api.lawDoc(key) : null), [key]);
  if (!key) return <div className="page">문서를 고르지 않았어요.</div>;
  if (error) return <div className="page alert error">{error}</div>;
  if (!d) return <Spinner text="전문을 여는 중…" />;
  return (
    <div className="page law law-doc">
      <p className="caption">
        <span className="kind">{d.kind_name}</span> {d.sub} {d.number && `· ${d.number}`} {d.date && `· ${d.date}`}{" "}
        {d.org && `· ${d.org}`}
      </p>
      <h2>{d.title}</h2>
      {d.url && (
        <a className="btn small" href={d.url} target="_blank" rel="noreferrer">
          원문 누리집에서 보기
        </a>
      )}
      {d.units.map((u, i) => (
        <section className="doc-unit" key={i}>
          <h4>
            {u.label}
            {u.link && (
              <a className="btn small" href={u.link} target="_blank" rel="noreferrer">
                파일
              </a>
            )}
          </h4>
          {u.text ? <div className="doc-text">{u.text}</div> : <p className="caption">(글자가 없는 항목이에요. 파일을 열어 보세요.)</p>}
          {u.cut && <p className="caption">… 너무 길어 앞부분만 보여요. 전체는 파일을 열어 보세요.</p>}
        </section>
      ))}
      <p className="caption">{NOTE}</p>
    </div>
  );
}
