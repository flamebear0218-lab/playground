"""설정 저장소: 허용 사용자 목록·화면 꾸미기 같은 '계속 남아야 하는' 작은 JSON 파일.

- GitHubStore: 비공개 저장소(playground-config)에 파일로 저장. Streamlit 서버는 재시작하면 파일이 지워지므로 여기에 둔다.
- LocalStore: 내 컴퓨터에서 시험할 때 (data/local_store 폴더). 배포 서버에서는 재시작하면 사라진다.
"""
from __future__ import annotations

import base64
import json
import pathlib
import urllib.error
import urllib.request
from typing import Callable


class Conflict(Exception):
    """그사이 다른 사람이 같은 파일을 고쳤다."""


class Store:
    def read(self, path: str) -> tuple[dict | None, str | None]:
        raise NotImplementedError

    def write(self, path: str, data: dict, sha: str | None, message: str) -> None:
        raise NotImplementedError

    def update(self, path: str, change: Callable[[dict], dict], message: str, default: dict) -> dict:
        """읽고 → 고치고 → 저장. 그사이 다른 사람이 고쳤으면 다시 읽어서 한 번 더."""
        for _ in range(3):
            data, sha = self.read(path)
            new = change(json.loads(json.dumps(data if data is not None else default)))
            try:
                self.write(path, new, sha, message)
                return new
            except Conflict:
                continue
        raise Conflict(f"{path}: 저장 충돌이 계속돼요. 잠시 뒤 다시 해 주세요.")


class LocalStore(Store):
    def __init__(self, folder: pathlib.Path):
        self.folder = folder

    def read(self, path):
        f = self.folder / path
        if not f.exists():
            return None, None
        text = f.read_text("utf-8")
        return json.loads(text), str(hash(text))

    def write(self, path, data, sha, message):
        f = self.folder / path
        f.parent.mkdir(parents=True, exist_ok=True)
        if f.exists() and sha != str(hash(f.read_text("utf-8"))):
            raise Conflict(path)
        f.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


class GitHubStore(Store):
    API = "https://api.github.com/repos/{repo}/contents/{path}"

    def __init__(self, repo: str, token: str):
        self.repo, self.token = repo, token

    def _req(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(
            self.API.format(repo=self.repo, path=path), method=method,
            data=json.dumps(body).encode() if body else None,
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "hff-portal"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode())

    def read(self, path):
        try:
            r = self._req("GET", path)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, None
            raise
        return json.loads(base64.b64decode(r["content"]).decode("utf-8")), r["sha"]

    def write(self, path, data, sha, message):
        body = {"message": message,
                "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=2).encode()).decode()}
        if sha:
            body["sha"] = sha
        try:
            self._req("PUT", path, body)
        except urllib.error.HTTPError as e:
            if e.code in (409, 422):  # 그사이 바뀜
                raise Conflict(path) from e
            raise
