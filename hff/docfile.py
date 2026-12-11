"""파일 속 글자 뽑기: PDF · 한글(HWP, HWPX) · 워드(DOCX). 그림(GIF·JPG 등)은 글자가 없어서 건너뛴다.

외부 프로그램 없이 파이썬만으로 (서버 상자를 가볍게):
- PDF: pypdf
- HWPX: 압축 파일 안의 Contents/section*.xml 에서 <hp:t> 글자
- HWP(5.0): OLE 파일 안 BodyText/Section* 를 풀어(zlib) 문단 글(PARA_TEXT 기록)만 모은다 — 한컴 공개 형식 문서 기준
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
import zlib
from xml.etree import ElementTree

VERSION = "1"  # 뽑는 방법을 고치면 올린다 → 다시 받아 뽑는다


class Unsupported(Exception):
    """읽을 수 없는 종류 (그림·암호 걸린 배포용 한글 등)."""


def kind_of(data: bytes) -> str:
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            return "zip"
        if any(n.startswith("Contents/section") for n in names):
            return "hwpx"
        if "word/document.xml" in names:
            return "docx"
        return "zip"
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "hwp" if b"F\x00i\x00l\x00e\x00H\x00e\x00a\x00d\x00e\x00r" in data[:200000] else "ole"
    if data[:6] in (b"GIF87a", b"GIF89a") or data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" \
            or data[:2] == b"BM" or data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image"
    if data[:5] == b"<?xml" and b"<HWPML" in data[:2000]:
        return "hwpml"
    head = data[:300].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html", b"<script")) or (len(data) < 200 and b"<" in head):
        return "html"
    return "unknown"


_BAD = re.compile("[\ud800-\udfff\x00]")  # 짝 없는 글자 조각(깨진 글자)·NUL: 저장할 수 없어서 지운다 (2026-12 실수)


def tidy(text: str) -> str:
    text = _BAD.sub("", text)
    lines = [" ".join(line.split()) for line in text.replace("\r", "\n").split("\n")]
    out, blank = [], False
    for line in lines:
        if line:
            out.append(line)
            blank = False
        elif not blank and out:
            out.append("")
            blank = True
    return "\n".join(out).strip()


def pdf_text(data: bytes) -> str:
    import pypdf
    r = pypdf.PdfReader(io.BytesIO(data))
    if r.is_encrypted:
        try:
            r.decrypt("")
        except Exception as e:  # noqa: BLE001
            raise Unsupported("암호 걸린 PDF") from e
    return "\n".join(p.extract_text() or "" for p in r.pages)


def _xml_text(xml: bytes, para_tags=("p",), text_tags=("t",)) -> str:
    """태그 이름(앞의 네임스페이스는 무시)으로 문단·글자를 모은다. 표 안 글자도 문단이라 함께 나온다."""
    root = ElementTree.fromstring(xml)
    out: list[str] = []

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    def para(el) -> str:
        return "".join("".join(x.itertext()) for x in el.iter() if local(x.tag) in text_tags)

    # 문단 안에 문단(표 칸)이 있으면 바깥 문단을 통째로 읽지 말고 가장 안쪽 문단마다 읽는다
    for el in root.iter():
        if local(el.tag) in para_tags and not any(local(c.tag) in para_tags for c in el.iter() if c is not el):
            out.append(para(el))
    return "\n".join(out)


def hwpx_text(data: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(data))
    secs = sorted((n for n in z.namelist() if re.match(r"Contents/section\d+\.xml$", n)),
                  key=lambda n: int(re.findall(r"\d+", n)[-1]))
    return "\n".join(_xml_text(z.read(n)) for n in secs)


def docx_text(data: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(data))
    return _xml_text(z.read("word/document.xml"))


# ---------- HWP 5.0 ----------
PARA_TEXT = 67  # HWPTAG_BEGIN(16) + 51
# 글자 대신 들어가는 조종 문자: 이것들은 8글자(16바이트) 자리를 차지한다 (한컴 형식 문서 '제어 문자')
_WIDE = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23}


def _records(buf: bytes):
    i, n = 0, len(buf)
    while i + 4 <= n:
        h = struct.unpack_from("<I", buf, i)[0]
        i += 4
        tag, size = h & 0x3FF, (h >> 20) & 0xFFF
        if size == 0xFFF:
            if i + 4 > n:
                return
            size = struct.unpack_from("<I", buf, i)[0]
            i += 4
        yield tag, buf[i:i + size]
        i += size


def para_text(b: bytes) -> str:
    out, i, n = [], 0, len(b) // 2
    while i < n:
        c = struct.unpack_from("<H", b, i * 2)[0]
        if c >= 32:
            out.append(chr(c))
            i += 1
        elif c in _WIDE:
            if c == 9:
                out.append(" ")
            i += 8
        else:
            if c in (10, 13):
                out.append("\n")
            elif c == 24:
                out.append("-")
            elif c in (30, 31):
                out.append(" ")
            i += 1
    return "".join(out)


def hwp_text(data: bytes) -> str:
    import olefile
    ole = olefile.OleFileIO(io.BytesIO(data))
    header = ole.openstream("FileHeader").read()
    flags = struct.unpack_from("<I", header, 36)[0]
    compressed, encrypted, distribution = flags & 1, flags & 2, flags & 4
    if encrypted:
        raise Unsupported("암호 걸린 한글 파일")
    streams = sorted((e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText" and e[1].startswith("Section")),
                     key=lambda e: int(e[1][7:] or 0))
    if not streams:
        if distribution or any(e[0] == "ViewText" for e in ole.listdir()):
            raise Unsupported("배포용 한글 파일 (글자가 잠겨 있음)")
        raise Unsupported("본문 없음")
    out = []
    for e in streams:
        raw = ole.openstream(e).read()
        if compressed:
            raw = zlib.decompress(raw, -15)
        out += [para_text(body) for tag, body in _records(raw) if tag == PARA_TEXT]
    return "\n".join(out)


def hwpml_text(data: bytes) -> str:
    """옛 한글 XML 형식(HWPML): <P> 문단 안의 <CHAR> 글자."""
    return _xml_text(data, para_tags=("P",), text_tags=("CHAR",))


def _zip_name(info: zipfile.ZipInfo) -> str:
    if info.flag_bits & 0x800:  # 이름이 UTF-8로 적힌 압축
        return info.filename
    try:  # 한국 윈도우에서 만든 압축은 이름이 CP949
        return info.filename.encode("cp437").decode("cp949")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def zip_text(data: bytes) -> str:
    """압축 파일: 안의 파일을 이름 순서대로 하나씩 읽어 이어 붙인다 (읽을 수 없는 것은 건너뜀)."""
    z = zipfile.ZipFile(io.BytesIO(data))
    out = []
    for info in sorted(z.infolist(), key=_zip_name):
        if info.is_dir() or info.file_size > 60_000_000:
            continue
        inner = z.read(info)
        kind = kind_of(inner)
        reader = READERS.get(kind) if kind != "zip" else None  # 압축 속 압축은 풀지 않는다
        if reader:
            name = _zip_name(info).rsplit("/", 1)[-1]
            out.append(f"[{name}]\n{reader(inner)}")
    if not out:
        raise Unsupported("압축 안에 읽을 수 있는 파일이 없음")
    return "\n\n".join(out)


READERS = {"pdf": pdf_text, "hwpx": hwpx_text, "docx": docx_text, "hwp": hwp_text, "hwpml": hwpml_text}
ALL_READERS = {**READERS, "zip": zip_text}


def extract(data: bytes) -> tuple[str, str]:
    """(종류, 글자). 못 읽는 종류면 Unsupported."""
    kind = kind_of(data)
    if kind == "image":
        raise Unsupported("그림 파일 (글자 없음)")
    if kind == "html":
        raise Unsupported("파일 대신 웹 페이지 (파일이 없음)")
    reader = ALL_READERS.get(kind)
    if reader is None:
        raise Unsupported(f"읽을 수 없는 종류 ({kind})")
    return kind, tidy(reader(data))
