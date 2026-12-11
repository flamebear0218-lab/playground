// 묶음 화면(건강기능식품·일반식품·관리), 로그인 화면, 권한 없음 화면
import { useState } from "react";
import { api } from "../api";
import { Cards, Crumb, useMe, useMeta, type CardItem } from "../components/ui";

export function GroupPage({ group }: { group: string }) {
  const meta = useMeta();
  const items: CardItem[] =
    group === "관리"
      ? [{ title: "사용자 관리", desc: "허용한 이메일·권한·접속 기록 관리", to: "/admin-users" }]
      : Object.entries(meta.tabs)
          .filter(([, t]) => t.group === group)
          .map(([k, t]) => ({ title: t.title, desc: t.desc, to: `/${k}` }));
  return (
    <div className="page">
      <Crumb parts={[["홈", "/"], [group, null]]} />
      <h2>{group}</h2>
      <Cards items={items} />
    </div>
  );
}

export function LoginScreen() {
  const me = useMe();
  const failed = new URLSearchParams(window.location.search).has("login_error");
  return (
    <div className="login">
      <img src="/logo_light.png" alt="FromSon" />
      <p>
        관리자에게 사용 권한을 받은 뒤,
        <br />
        구글 계정으로 로그인해 주세요.
      </p>
      {failed && <div className="alert warn">로그인하지 못했어요. 다시 해 주세요.</div>}
      <a className="btn primary wide" href="/api/auth/login">
        Google 계정으로 로그인
      </a>
      {me.contact && <p className="caption">문의: {me.contact}</p>}
    </div>
  );
}

export function DeniedScreen() {
  const me = useMe();
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  return (
    <div className="login">
      <h3>사용 권한이 없어요</h3>
      <p>
        <b>{me.email}</b> 계정은 아직 허용되지 않았어요.
        <br />
        아래 버튼으로 관리자에게 사용을 요청할 수 있어요.
      </p>
      {msg && <div className={"alert " + (msg.ok ? "ok" : "error")}>{msg.text}</div>}
      <div className="row-actions center">
        <button
          className="btn primary"
          onClick={() =>
            api.requestAccess().then(
              () => setMsg({ ok: true, text: "요청을 보냈어요. 관리자가 허용하면 다시 로그인해 주세요." }),
              (e: Error) => setMsg({ ok: false, text: e.message }),
            )
          }
        >
          사용 요청 보내기
        </button>
        {me.auth_on && (
          <button className="btn" onClick={() => api.logout().then(() => (window.location.href = "/api/auth/login"))}>
            다른 계정으로 로그인
          </button>
        )}
      </div>
    </div>
  );
}
