// 서버(API)와 주고받는 부분. 화면 코드는 여기 함수만 부른다.

export type Go = { table: string; field: string; value: string };

export type TabMeta = {
  group: string;
  title: string;
  desc: string;
  fields: string[];
  vocab: Record<string, string | null>;
  list: Record<string, string>;
  meta: Record<string, string>;
  body: Record<string, string>;
  title_col: string;
};

export type FoodStatus = { status: "ready" | "loading" | "error" | "missing"; progress: number; error: string };

export type Meta = {
  tabs: Record<string, TabMeta>;
  groups: Record<string, string>;
  home_tables: Record<string, string>;
  compare_max: number;
  vocab: Record<string, string>;
  ai_on: boolean;
  law_ai_on: boolean;
  food: FoodStatus;
  role: string;
  email: string;
};

export type Me = {
  auth_on: boolean;
  contact: string;
  logged_in: boolean;
  email: string;
  role: "admin" | "user" | "open" | null;
  name: string;
};

export type Row = Record<string, string | number> & { _id: number; _matched?: number };

export type Term = { label: string; text: string; alts: string[] };

export type SearchResult =
  | { status: "empty" }
  | ({ status: "loading" } & FoodStatus)
  | {
      status: "ok";
      total: number;
      total_all: number;
      limit: number;
      rows: Row[];
      partial: Row[];
      need: number;
      terms: Term[];
      words: string[];
    };

export type RawInfo = {
  raw: string;
  lines: { kind: string; functionality: string; intake: string }[];
  note?: string;
  go: Go;
  go_label: string;
};

export type Spec = { test_item: string; spec: string; unit: string; source: string };

export type Detail = {
  row: Record<string, string | number>;
  company_go: Go | null;
  raw_info: RawInfo[];
  users: { count: number; label: string; go: Go | null } | null;
  specs: Spec[];
};

export type HomeResult = {
  q: string;
  is_question?: boolean;
  search_q?: string;
  groups: { table: string; name: string; status: string; total?: number; rows?: Row[]; words?: string[] }[];
};

export type AiAnswer = {
  status: string;
  text: string;
  note: string;
  used: { kind: string; title: string; go: Go }[];
  terms: string[];
  cached: boolean;
  left: number | null; // null = 무제한
  detail: boolean;
  detail_name: string;
  cost?: { model: string; won: number; input: number; output: number };
};

export type LawSource = { key: string; kind: string; title: string; label: string; date: string; url: string; text?: string };
export type LawDoc = {
  key: string;
  kind_name: string;
  title: string;
  sub: string;
  org: string;
  number: string;
  date: string;
  url: string;
  units: { part: string; label: string; text: string; cut: boolean; link: string }[];
};
export type LawTurn = { q: string; a: string };
export type LawLibItem = { key: string; kind: string; kind_name: string; title: string; sub: string; org: string; number: string; date: string };
export type LawLibrary = {
  total: number;
  page: number;
  size: number;
  pages: number;
  items: LawLibItem[];
  kinds: { kind: string; name: string; n: number }[];
  all: number;
};
export type LawSearch = { terms: string[]; hits: LawSource[]; ready: boolean };
export type LawAnswer = Omit<AiAnswer, "used"> & { used: LawSource[] };

export type Stats = {
  kpis: { n: number | null; label: string }[];
  built_at: string;
  food_through: string | null;
  food_stale_days: number | null;
};

export type Theme = {
  menu_bg: string;
  menu_text: string;
  menu_active: string;
  highlight: string;
  font_scale: number;
  radius: number;
};

export type UserRow = {
  email: string;
  memo: string;
  role: "user" | "admin";
  active: boolean;
  last_login: string;
  logins: number;
  added_at: string;
};

export type AdminUsers = {
  users: UserRow[];
  requests: { email: string; name: string; at: string }[];
  store: { ok: boolean; message: string };
  me: string;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { credentials: "same-origin", ...init });
  if (!res.ok) {
    let msg = `오류 ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* 글자가 아닌 오류 */
    }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

/** 검색 조건 → 주소 뒤에 붙는 글 (f=기준&q=검색어 를 조건 수만큼) */
export function condQuery(conds: { f: string; q: string }[]): string {
  const p = new URLSearchParams();
  for (const c of conds) {
    p.append("f", c.f);
    p.append("q", c.q);
  }
  return p.toString();
}

export const api = {
  me: () => call<Me>("/api/me"),
  meta: () => call<Meta>("/api/meta"),
  theme: () => call<Theme>("/api/theme"),
  stats: () => call<Stats>("/api/stats"),
  search: (table: string, conds: { f: string; q: string }[]) =>
    call<SearchResult>(`/api/search/${table}?${condQuery(conds)}`),
  exportUrl: (table: string, conds: { f: string; q: string }[]) => `/api/export/${table}?${condQuery(conds)}`,
  detail: (table: string, id: number) => call<Detail>(`/api/detail/${table}/${id}`),
  home: (q: string) => call<HomeResult>(`/api/home?q=${encodeURIComponent(q)}`),
  ai: (q: string, detail: boolean) => askOnce<AiAnswer>(q, detail, "/api/ai"),
  lawSearch: (q: string) => call<LawSearch>(`/api/law/search?q=${encodeURIComponent(q)}`),
  lawAsk: (q: string, detail: boolean, prev: LawTurn[] = []) => askOnce<LawAnswer>(q, detail, "/api/law/ask", prev),
  lawLibrary: (p: Record<string, string>) => call<LawLibrary>(`/api/law/library?${new URLSearchParams(p)}`),
  lawDoc: (key: string) => call<LawDoc>(`/api/law/doc?key=${encodeURIComponent(key)}`),
  logout: () => call<{ ok: boolean }>("/api/auth/logout", { method: "POST" }),
  requestAccess: () => call<{ ok: boolean }>("/api/access-request", { method: "POST" }),
  adminState: () => call<{ is_admin: boolean; unlocked: boolean; has_password: boolean }>("/api/admin/state"),
  adminUnlock: (password: string) => call<{ ok: boolean }>("/api/admin/unlock", json("POST", { password })),
  adminUsers: () => call<AdminUsers>("/api/admin/users"),
  adminAdd: (email: string, role: string, memo: string) =>
    call<{ ok: boolean }>("/api/admin/users", json("POST", { email, role, memo })),
  adminSave: (rows: (UserRow & { delete: boolean })[]) => call<{ ok: boolean }>("/api/admin/users", json("PUT", { rows })),
  adminReject: (email: string) => call<{ ok: boolean }>("/api/admin/requests/reject", json("POST", { email })),
};

/** 같은 AI 질문이 아직 진행 중이면 새로 묻지 않고 그 답을 같이 기다린다 (두 번 눌러도 비용은 한 번). */
const inflight = new Map<string, Promise<unknown>>();
function askOnce<T>(q: string, detail: boolean, url: string, prev: LawTurn[] = []): Promise<T> {
  const key = `${url}:${detail ? 1 : 0}:${prev.map((t) => t.q).join("|")}:${q}`;
  let p = inflight.get(key) as Promise<T> | undefined;
  if (!p) {
    p = call<T>(url, json("POST", prev.length ? { q, detail, prev } : { q, detail })).finally(() =>
      inflight.delete(key),
    );
    inflight.set(key, p);
  }
  return p;
}

/** 자동완성 목록: 한 번 받으면 브라우저에 저장해 두고 다시 쓴다. [원래 말, 비교용 말] 목록. */
const vocabCache = new Map<string, Promise<[string, string][]>>();

export function loadVocab(name: string, version: string): Promise<[string, string][]> {
  const key = `${name}@${version}`;
  let p = vocabCache.get(key);
  if (!p) {
    p = fetch(`/api/vocab/${name}?v=${version}`)
      .then((r) => (r.ok ? r.json() : []))
      .then((words: string[]) => words.map((w) => [w, w.toLowerCase().replace(/\s+/g, "")] as [string, string]))
      .catch(() => []);
    vocabCache.set(key, p);
  }
  return p;
}

/** 이동 정보 → 화면 주소 */
export function goPath(go: Go): string {
  return `/${go.table}?${condQuery([{ f: go.field, q: go.value }])}`;
}
