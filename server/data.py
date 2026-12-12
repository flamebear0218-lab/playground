"""데이터: 검색 파일(SQLite)을 열어 두고, 일반식품 파일을 뒤에서 받고, 자동완성 목록을 만든다.

- 건강기능식품: 저장소의 data/hff.sqlite.xz를 풀어 쓴다. 내용 지문(판)이 바뀌면 다시 풀고 색인도 새로 만든다.
- 일반식품(109만 건): GitHub Release의 압축 파일을 처음 한 번 받아 둔다. 받는 동안 다른 메뉴는 그대로 쓸 수 있다.
- 연결은 일하는 줄(스레드)마다 따로 만든다. 여러 사람이 동시에 찾아도 서로 엉키지 않게.
"""
from __future__ import annotations

import collections
import json
import pathlib
import sqlite3
import threading
import time

from hff import food, gramindex, vocab
from hff.links import NotifiedIndex, RecogIndex
from hff.search import DB, DB_XZ, data_version, open_db


def _connect(path: pathlib.Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


class GramFile:
    """검색 색인 파일 하나 (데이터 파일 옆 *_gram.sqlite). 판이 다르면 다시 만들고, 다 되면 연결에 붙인다."""

    def __init__(self, src: pathlib.Path, tables: list[str]):
        self.src, self.tables = src, tables
        self.path = src.with_name(src.stem + "_gram.sqlite")
        self.ready_key = ""      # 다 만든 색인의 판 (데이터 판:GRAM_REV)
        self.building = ""       # 지금 만드는 판
        self.error = ""
        self.seconds = 0.0
        self._lock = threading.Lock()

    def ready(self, version: str) -> bool:
        return bool(version) and self.ready_key == gramindex.key(version)

    def ensure(self, version: str, background: bool = True) -> None:
        k = gramindex.key(version)
        if gramindex.built_version(self.path) == k:  # 전에 만들어 둔 것 (서버를 다시 켜도 남는다)
            self.ready_key = k
            return
        with self._lock:
            if self.building == k:
                return
            self.building = k
        if background:
            threading.Thread(target=self._build, args=(k,), daemon=True).start()
        else:
            self._build(k)

    def _build(self, k: str) -> None:
        t = time.time()
        try:
            gramindex.build(self.src, self.path, self.tables, k)
            self.ready_key, self.error = k, ""
        except Exception as e:  # noqa: BLE001 (색인이 없어도 검색은 된다. 느릴 뿐)
            self.error = f"{type(e).__name__}: {e}"
        finally:
            self.seconds = round(time.time() - t, 1)
            with self._lock:
                if self.building == k:
                    self.building = ""

    def attach(self, local, con: sqlite3.Connection, version: str) -> None:
        """이 일하는 줄의 연결에 아직 안 붙였고, 색인이 준비됐으면 붙인다."""
        if getattr(local, "gram", "") == version or not self.ready(version):
            return
        try:
            gramindex.attach(con, self.path)
            local.gram = version
        except sqlite3.Error as e:
            self.error = f"붙이기 실패: {e}"

    def status(self, version: str) -> dict:
        return {"ready": self.ready(version), "building": bool(self.building), "error": self.error,
                "seconds": self.seconds}


class Vocab:
    """자동완성 목록: 이름 → (판, JSON 글자). 브라우저는 /api/vocab/이름?v=판 으로 한 번만 받아 그 안에서 거른다."""

    def __init__(self):
        self.lists: dict[str, tuple[str, bytes]] = {}

    def put(self, name: str, version: str, words: list[str]) -> None:
        self.lists[name] = (version[:12], json.dumps(words, ensure_ascii=False, separators=(",", ":")).encode())

    def versions(self) -> dict[str, str]:
        return {k: v for k, (v, _) in self.lists.items()}


class HffData:
    """건강기능식품 검색 파일."""

    CHECK_EVERY = 600  # 10분마다 파일이 바뀌었는지 본다

    def __init__(self, xz_path: pathlib.Path = DB_XZ, db_path: pathlib.Path = DB, vocab_store: Vocab | None = None,
                 build_vocab: bool = True, gram_background: bool = True):
        self.xz_path, self.db_path = xz_path, db_path
        self.gram = GramFile(db_path, ["products"])
        self.gram_background = gram_background
        self.vocab = vocab_store or Vocab()
        self.build_vocab = build_vocab
        self.version = ""
        self.idx: RecogIndex | None = None
        self.nidx: NotifiedIndex | None = None
        self.raw_words: list[str] = []      # 원재료 이름 (AI가 질문에서 찾을 말 뽑을 때)
        self.names: list[str] = []          # 고시형 원료 이름
        self._local = threading.local()
        self._lock = threading.Lock()
        self._checked = 0.0
        self.refresh(force=True)

    def refresh(self, force: bool = False) -> None:
        if not force and time.time() - self._checked < self.CHECK_EVERY:
            return
        with self._lock:
            self._checked = time.time()
            ver = data_version(self.xz_path)
            if ver == self.version:
                return
            con = open_db(self.xz_path, self.db_path)  # 새 판이면 여기서 다시 푼다
            idx, nidx = RecogIndex(con), NotifiedIndex(con)
            raw = vocab.terms_from(x for r in con.execute(
                "SELECT raw_materials, indiv_raw, etc_raw, cap_raw FROM products") for x in r)
            names = vocab.distinct(r[0] for r in con.execute("SELECT name FROM notified"))
            self.idx, self.nidx, self.raw_words, self.names = idx, nidx, raw, names
            if self.build_vocab:
                self._write_vocab(con, ver, raw, names)
            con.close()
            self.version = ver
        self.gram.ensure(self.version, background=self.gram_background)

    def _write_vocab(self, con, ver: str, raw: list[str], names: list[str]) -> None:
        q = lambda sql: (r[0] for r in con.execute(sql))  # noqa: E731
        cats = vocab.distinct(q("SELECT category FROM products"))
        shapes = vocab.distinct(q("SELECT shape FROM products"))
        comps = vocab.distinct(q("SELECT company FROM products"))
        rnames = vocab.distinct(r[0] for t in ("recognized", "individual")
                                for r in con.execute(f"SELECT raw_name FROM {t}"))
        put = lambda n, w: self.vocab.put(n, ver, w)  # noqa: E731
        put("p_raw", raw), put("p_cat", cats), put("p_shape", shapes), put("p_company", comps)
        put("p_all", vocab.merge(raw, cats)), put("n_name", names), put("r_name", rnames)

    def con(self) -> sqlite3.Connection:
        """이 일하는 줄(스레드)의 연결. 판이 바뀌었으면 새로 연다."""
        self.refresh()
        c = getattr(self._local, "con", None)
        if c is None or getattr(self._local, "ver", None) != self.version:
            c = _connect(self.db_path)
            self._local.con, self._local.ver, self._local.gram = c, self.version, ""
        self.gram.attach(self._local, c, self.version)
        return c

    def built_at(self) -> str:
        try:
            return self.con().execute("SELECT v FROM meta WHERE k='built_at'").fetchone()[0]
        except Exception:  # noqa: BLE001 (예전 파일에는 기록이 없다)
            return "-"


class FoodData:
    """일반식품 검색 파일. 없거나 판이 다르면 뒤에서 받는다 (1~2분)."""

    def __init__(self, version_file: pathlib.Path = food.VERSION_FILE, db_path: pathlib.Path = food.DB,
                 vocab_store: Vocab | None = None, download: bool = True):
        self.version_file, self.db_path = version_file, db_path
        self.vocab = vocab_store or Vocab()
        self.version = version_file.read_text().strip() if version_file.exists() else ""
        self.progress, self.error, self.ready = 0.0, "", False
        self.raw_top: list[str] = []
        self.gram = GramFile(db_path, ["foods"])
        self._local = threading.local()
        if not self.version:
            return
        if download:
            threading.Thread(target=self._run, daemon=True).start()
        else:
            self._run()

    def status(self) -> str:
        if self.ready:
            return "ready"
        if self.error:
            return "error"
        return "loading" if self.version else "missing"

    def _run(self) -> None:
        try:
            if self.db_path == food.DB:  # 실제 서버: 받아 둔 판이 최신이 아니면 받는다 (시험에서는 만든 파일 그대로)
                have = food.LOCAL_VERSION.read_text().strip() if food.LOCAL_VERSION.exists() else ""
                if not self.db_path.exists() or have != self.version:
                    food.download_db(self.version, progress=lambda x: setattr(self, "progress", x))
            _connect(self.db_path).execute("SELECT 1 FROM foods LIMIT 1")
            self.ready = True
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
            return
        self.gram.ensure(self.version, background=False)  # 이미 뒤에서 도는 중. 다 될 때까지는 예전 방식으로 찾는다
        try:  # 자동완성 목록 (몇 초~수십 초. 그동안은 추천 없이 검색만)
            c = _connect(self.db_path)
            raw = vocab.terms_from((r[0] for r in c.execute("SELECT raw FROM foods")), min_count=10)
            types = vocab.distinct(r[0] for r in c.execute("SELECT food_type FROM foods"))
            comps = vocab.distinct((r[0] for r in c.execute("SELECT company FROM foods")), min_count=5)
            v = self.version
            self.vocab.put("f_raw", v, raw), self.vocab.put("f_type", v, types)
            self.vocab.put("f_company", v, comps), self.vocab.put("f_all", v, vocab.merge(raw, types))
            self.raw_top = raw[:6000]
            c.close()
        except Exception:  # noqa: BLE001 (추천이 없어도 검색은 된다)
            pass

    def con(self) -> sqlite3.Connection | None:
        if not self.ready:
            return None
        c = getattr(self._local, "con", None)
        if c is None:
            c = _connect(self.db_path)
            self._local.con, self._local.gram = c, ""
        self.gram.attach(self._local, c, self.version)
        return c

    def updated_through(self) -> str | None:
        c = self.con()
        return food.get_meta(c, "updated_through") if c is not None else None


class LRU:
    """최근에 쓴 것만 몇 개 저장해 두는 작은 보관함 (같은 검색을 다시 하지 않게)."""

    def __init__(self, size: int):
        self.size, self.d, self.lock = size, collections.OrderedDict(), threading.Lock()

    def get(self, key):
        with self.lock:
            if key in self.d:
                self.d.move_to_end(key)
                return self.d[key]
        return None

    def put(self, key, value) -> None:
        with self.lock:
            self.d[key] = value
            self.d.move_to_end(key)
            while len(self.d) > self.size:
                self.d.popitem(last=False)


class AiCache:
    """AI 답 보관함: 파일(SQLite)에 7일 동안 둔다. 서버를 다시 켜도(코드 업데이트 등) 남아서, 같은 질문은 계속 0원.
    열쇠에 데이터 판이 들어 있어서, 데이터가 바뀌면 옛 답은 저절로 안 쓰인다 (바뀐 자료로 다시 답한다)."""

    TTL = 7 * 24 * 3600
    MAX = 5000  # 이보다 많아지면 오래된 것부터 지운다

    def __init__(self, path: pathlib.Path | str):
        self.lock = threading.Lock()
        try:
            pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.con = sqlite3.connect(str(path), check_same_thread=False)
            self.con.execute("CREATE TABLE IF NOT EXISTS ai (k TEXT PRIMARY KEY, at REAL, v TEXT)")
        except sqlite3.Error:  # 파일을 못 쓰는 곳이면 메모리에만 (서버를 다시 켜면 사라짐)
            self.con = sqlite3.connect(":memory:", check_same_thread=False)
            self.con.execute("CREATE TABLE ai (k TEXT PRIMARY KEY, at REAL, v TEXT)")

    @staticmethod
    def _key(key) -> str:
        return json.dumps(list(key), ensure_ascii=False)

    def get(self, key):
        from hff import ai
        with self.lock:
            row = self.con.execute("SELECT at, v FROM ai WHERE k = ?", (self._key(key),)).fetchone()
        if row is None or time.time() - row[0] > self.TTL:
            return None
        d = json.loads(row[1])
        d["used"] = [ai.Evidence(**e) for e in d.get("used", [])]
        d["tokens"] = tuple(d.get("tokens", (0, 0)))
        return ai.Answer(**d)

    def get_raw(self, key):
        """저장해 둔 그대로(dict) 꺼내기 (법령 AI 답 등)."""
        with self.lock:
            row = self.con.execute("SELECT at, v FROM ai WHERE k = ?", (self._key(key),)).fetchone()
        if row is None or time.time() - row[0] > self.TTL:
            return None
        return json.loads(row[1])

    def put_raw(self, key, value: dict) -> None:
        v = json.dumps(value, ensure_ascii=False)
        with self.lock:
            self.con.execute("INSERT OR REPLACE INTO ai (k, at, v) VALUES (?, ?, ?)", (self._key(key), time.time(), v))
            self.con.commit()

    def put(self, key, ans) -> None:
        import dataclasses
        v = json.dumps(dataclasses.asdict(ans), ensure_ascii=False)
        with self.lock:
            self.con.execute("INSERT OR REPLACE INTO ai (k, at, v) VALUES (?, ?, ?)", (self._key(key), time.time(), v))
            self.con.execute("DELETE FROM ai WHERE at < ?", (time.time() - self.TTL,))
            self.con.execute("DELETE FROM ai WHERE k NOT IN (SELECT k FROM ai ORDER BY at DESC LIMIT ?)", (self.MAX,))
            self.con.commit()
