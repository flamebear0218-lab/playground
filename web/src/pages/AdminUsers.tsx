// 관리 > 사용자 관리: 허용 이메일·권한·사용 여부·접속 기록. 관리자라도 비밀번호를 한 번 더 확인한다.
import { useEffect, useState, type FormEvent } from "react";
import { api, type AdminUsers as Data, type UserRow } from "../api";
import { Crumb, Spinner } from "../components/ui";

export function AdminUsers() {
  const [unlocked, setUnlocked] = useState<boolean | null>(null);
  useEffect(() => {
    api.adminState().then((s) => setUnlocked(s.unlocked), () => setUnlocked(false));
  }, []);
  return (
    <div className="page">
      <Crumb parts={[["홈", "/"], ["관리", "/admin"], ["사용자 관리", null]]} />
      <h2>사용자 관리</h2>
      {unlocked === null ? <Spinner text="확인 중…" /> : unlocked ? <Users /> : <Unlock onOk={() => setUnlocked(true)} />}
    </div>
  );
}

function Unlock({ onOk }: { onOk: () => void }) {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    api.adminUnlock(pw).then(onOk, (x: Error) => setErr(x.message));
  };
  return (
    <form className="box narrow" onSubmit={submit}>
      <b>관리자 확인</b>
      <label className="field">
        관리 비밀번호
        <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoFocus />
      </label>
      {err && <div className="alert error">{err}</div>}
      <button className="btn primary">확인</button>
    </form>
  );
}

type Edit = UserRow & { delete: boolean };

function Users() {
  const [data, setData] = useState<Data | null>(null);
  const [rows, setRows] = useState<Edit[]>([]);
  const [flash, setFlash] = useState<{ ok: boolean; text: string } | null>(null);
  const [form, setForm] = useState({ email: "", memo: "", role: "user" });

  const load = () =>
    api.adminUsers().then(
      (d) => {
        setData(d);
        setRows(d.users.map((u) => ({ ...u, active: u.active ?? true, delete: false })));
      },
      (e: Error) => setFlash({ ok: false, text: e.message }),
    );
  useEffect(() => {
    load();
  }, []);

  const run = (p: Promise<unknown>, ok: string) =>
    p.then(
      () => {
        setFlash({ ok: true, text: ok });
        load();
        return true;
      },
      (e: Error) => {
        setFlash({ ok: false, text: e.message });
        return false;
      },
    );

  if (!data) return flash ? <div className="alert error">{flash.text}</div> : <Spinner text="불러오는 중…" />;
  const set = (i: number, c: Partial<Edit>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...c } : r)));

  return (
    <>
      <p className="caption">허용한 이메일만 사이트를 쓸 수 있어요. 구글 계정 이메일로 추가해 주세요.</p>
      {!data.store.ok && <div className="alert warn">{data.store.message}</div>}
      {flash && <div className={"alert " + (flash.ok ? "ok" : "error")}>{flash.text}</div>}

      {data.requests.length > 0 && (
        <div className="box">
          <b>📨 사용 요청 {data.requests.length}건</b>
          {data.requests.map((r) => (
            <div className="evidence" key={r.email}>
              <span>
                {r.email}{" "}
                <span className="muted">
                  {r.name} · {r.at}
                </span>
              </span>
              <span className="row-actions">
                <button className="btn small" onClick={() => run(api.adminAdd(r.email, "user", r.name), `${r.email} 허용했어요.`)}>
                  사용자로 허용
                </button>
                <button className="btn small" onClick={() => run(api.adminAdd(r.email, "admin", r.name), `${r.email} 허용했어요.`)}>
                  관리자로 허용
                </button>
                <button className="btn small" onClick={() => run(api.adminReject(r.email), `${r.email} 거절했어요.`)}>
                  거절
                </button>
              </span>
            </div>
          ))}
        </div>
      )}

      <form
        className="box"
        onSubmit={(e) => {
          e.preventDefault();
          run(api.adminAdd(form.email, form.role, form.memo), `${form.email} 추가했어요.`).then(
            (ok) => ok && setForm({ email: "", memo: "", role: "user" }),
          );
        }}
      >
        <b>사용자 추가</b>
        <div className="cond">
          <label className="field grow">
            이메일
            <input value={form.email} placeholder="name@gmail.com" onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </label>
          <label className="field grow">
            메모
            <input value={form.memo} onChange={(e) => setForm({ ...form, memo: e.target.value })} />
          </label>
          <label className="field">
            권한
            <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
              <option value="user">사용자</option>
              <option value="admin">관리자</option>
            </select>
          </label>
          <button className="btn primary">추가</button>
        </div>
      </form>

      {!rows.length ? (
        <div className="alert info">아직 추가한 사용자가 없어요.</div>
      ) : (
        <>
          <div className="table-wrap free">
            <table className="grid edit">
              <thead>
                <tr>
                  <th>이메일</th>
                  <th>메모</th>
                  <th>권한</th>
                  <th>사용</th>
                  <th>마지막 접속</th>
                  <th>접속 횟수</th>
                  <th>추가한 날</th>
                  <th>삭제</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((u, i) => (
                  <tr key={u.email} className={u.delete ? "deleted" : ""}>
                    <td>{u.email}</td>
                    <td>
                      <input value={u.memo ?? ""} onChange={(e) => set(i, { memo: e.target.value })} />
                    </td>
                    <td>
                      <select value={u.role} onChange={(e) => set(i, { role: e.target.value as UserRow["role"] })}>
                        <option value="user">사용자</option>
                        <option value="admin">관리자</option>
                      </select>
                    </td>
                    <td>
                      <input type="checkbox" checked={u.active} onChange={(e) => set(i, { active: e.target.checked })} />
                    </td>
                    <td>{u.last_login}</td>
                    <td>{u.logins ?? 0}</td>
                    <td>{u.added_at}</td>
                    <td>
                      <input type="checkbox" checked={u.delete} onChange={(e) => set(i, { delete: e.target.checked })} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="caption">'사용'을 끄면 로그인해도 못 써요. 삭제 칸을 고른 뒤 저장하면 지워져요.</p>
          <button className="btn primary" onClick={() => run(api.adminSave(rows), "저장했어요.")}>
            변경 저장
          </button>
        </>
      )}
    </>
  );
}
