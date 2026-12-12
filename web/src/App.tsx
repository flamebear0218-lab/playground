// 전체 틀: 로그인 확인 → 왼쪽 메뉴 + 화면. 화면 주소는 예전 사이트와 같다 (/products, /health …).
import { useEffect, useState } from "react";
import { BrowserRouter, Link, NavLink, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { api, type Me, type Meta, type Theme } from "./api";
import { MeContext, MetaContext, Spinner, useMe, useMeta } from "./components/ui";
import { Home } from "./pages/Home";
import { SearchPage } from "./pages/SearchPage";
import { AdminUsers } from "./pages/AdminUsers";
import { LawDocPage, LawPage } from "./pages/LawPage";
import { LawLibraryPage } from "./pages/LawLibrary";
import { DeniedScreen, GroupPage, LoginScreen } from "./pages/Other";

/** 관리자가 고른 색·크기(theme.json) → 화면 전체 색 변수 */
function applyTheme(t: Theme) {
  const s = document.documentElement.style;
  s.setProperty("--menu-bg", t.menu_bg);
  s.setProperty("--menu-text", t.menu_text);
  s.setProperty("--accent", t.menu_active);
  s.setProperty("--highlight", t.highlight);
  s.setProperty("--radius", `${t.radius}px`);
  s.fontSize = `${t.font_scale}%`;
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.theme().then(applyTheme, () => {});
    api.me().then(setMe, (e: Error) => setErr(e.message));
  }, []);
  if (err) return <div className="alert error center-page">서버에 연결하지 못했어요. 잠시 뒤 새로고침해 주세요. ({err})</div>;
  if (!me) return <Spinner text="여는 중…" />;
  return (
    <MeContext.Provider value={me}>
      {!me.logged_in ? <LoginScreen /> : me.role === null ? <DeniedScreen /> : <WithMeta />}
    </MeContext.Provider>
  );
}

function WithMeta() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const load = () =>
      api.meta().then(
        (m) => {
          setMeta(m);
          // 일반식품 파일·자동완성 목록이 아직 준비 중이면 조금 뒤 다시 확인
          if (m.food.status === "loading" || !m.vocab.f_all || !m.vocab.p_raw) timer = setTimeout(load, 15000);
        },
        (e: Error) => setErr(e.message),
      );
    load();
    return () => clearTimeout(timer);
  }, []);
  if (err) return <div className="alert error center-page">{err}</div>;
  if (!meta) return <Spinner text="여는 중…" />;
  const groups = Object.entries(meta.groups);
  return (
    <MetaContext.Provider value={meta}>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Home />} />
            <Route path="law" element={<LawPage />} />
            <Route path="law/doc" element={<LawDocPage />} />
            <Route path="law/library" element={<LawLibraryPage />} />
            {Object.keys(meta.tabs).map((t) => (
              <Route key={t} path={t} element={<SearchPage key={t} table={t} />} />
            ))}
            {groups.map(([g, slug]) =>
              g === "관리" && meta.role !== "admin" ? null : (
                <Route key={slug} path={slug} element={<GroupPage group={g} />} />
              ),
            )}
            {meta.role === "admin" && <Route path="admin-users" element={<AdminUsers />} />}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </MetaContext.Provider>
  );
}

function Layout() {
  const meta = useMeta();
  const me = useMe();
  const [open, setOpen] = useState(false); // 휴대폰: 메뉴 펼침
  // 컴퓨터: 메뉴 접기 (브라우저가 기억해서 다시 들어와도 그대로)
  const [closed, setClosed] = useState(() => localStorage.getItem("fromson.sideClosed") === "1");
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname, loc.search]);
  const toggle = (v: boolean) => {
    setClosed(v);
    localStorage.setItem("fromson.sideClosed", v ? "1" : "0");
  };

  const menu: Record<string, [string, string][]> = {};
  for (const [t, tab] of Object.entries(meta.tabs)) (menu[tab.group] ??= []).push([tab.title, `/${t}`]);
  if (meta.role === "admin") menu["관리"] = [["사용자 관리", "/admin-users"]];

  return (
    <div className={"layout" + (open ? " menu-open" : "") + (closed ? " side-closed" : "")}>
      <aside className="side">
        <button
          className="side-toggle"
          aria-label="메뉴 접기"
          title="메뉴 접기"
          onClick={() => (open ? setOpen(false) : toggle(true))}
        >
          «
        </button>
        <Link to="/" className="logo" aria-label="홈으로">
          <img src="/logo_dark.png" alt="FromSON" />
        </Link>
        <nav>
          <NavLink to="/" end className="top">
            홈
          </NavLink>
          <div className="side-grp">
            <NavLink to="/law" className="sec">
              법령
            </NavLink>
            <div className="sub">
              <NavLink to="/law" end>
                질의
              </NavLink>
              <NavLink to="/law/library">자료실</NavLink>
            </div>
          </div>
          {Object.entries(menu).map(([g, items]) => (
            <div key={g} className="side-grp">
              <NavLink to={`/${meta.groups[g]}`} end className="sec">
                {g}
              </NavLink>
              <div className="sub">
                {items.map(([title, to]) => (
                  <NavLink key={to} to={to}>
                    {title}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
        {me.email && (
          <div className="user">
            <div>
              {me.email} ({me.role === "admin" ? "관리자" : "사용자"})
            </div>
            {me.auth_on && (
              <button className="btn side-btn" onClick={() => api.logout().then(() => (window.location.href = "/"))}>
                로그아웃
              </button>
            )}
          </div>
        )}
      </aside>
      <button className="side-open" aria-label="메뉴 펴기" title="메뉴 펴기" onClick={() => toggle(false)}>
        »
      </button>
      <div className="backdrop" onClick={() => setOpen(false)} />
      <main>
        <button className="menu-btn" aria-label="메뉴" onClick={() => setOpen(!open)}>
          ☰
        </button>
        <Outlet />
        <footer className="caption">자료: 식품의약품안전처 식품안전나라 Open API · 법제처 국가법령정보 Open API</footer>
      </main>
    </div>
  );
}
