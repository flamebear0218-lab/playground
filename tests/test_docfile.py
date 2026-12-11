"""파일 글자 뽑기 시험: 시험 안에서 작은 파일을 직접 만들어 확인한다 (실제 법제처 파일 아님)."""
import io
import struct
import zipfile

import pytest

from hff import docfile


def hwpx(paragraphs: list[str]) -> bytes:
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section"'
    body = "".join(f"<hp:p><hp:run><hp:t>{t}</hp:t></hp:run></hp:p>" for t in paragraphs)
    # 표: 문단 안에 표 → 칸마다 문단
    body += ("<hp:p><hp:run><hp:tbl><hp:tr><hp:tc><hp:subList><hp:p><hp:run><hp:t>칸1</hp:t></hp:run></hp:p></hp:subList></hp:tc>"
             "<hp:tc><hp:subList><hp:p><hp:run><hp:t>칸<hp:tab/>2</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/section1.xml", f"<hs:sec {ns}><hp:p><hp:run><hp:t>둘째 구역</hp:t></hp:run></hp:p></hs:sec>")
        z.writestr("Contents/section0.xml", f"<hs:sec {ns}>{body}</hs:sec>")
    return buf.getvalue()


def test_hwpx_paragraphs_tables_and_section_order():
    kind, text = docfile.extract(hwpx(["[별표 1]", "기준   및  규격"]))
    assert kind == "hwpx"
    assert text.splitlines() == ["[별표 1]", "기준 및 규격", "칸1", "칸2", "둘째 구역"]


def test_kinds_we_skip_say_why():
    with pytest.raises(docfile.Unsupported, match="그림"):
        docfile.extract(b"GIF89a" + b"\0" * 20)
    with pytest.raises(docfile.Unsupported, match="웹 페이지"):
        docfile.extract(b"<script>alert('no file')</script>")
    with pytest.raises(docfile.Unsupported):
        docfile.extract(b"\x00\x01 strange file")


def _rec(tag: int, body: bytes) -> bytes:
    return struct.pack("<I", tag | (len(body) << 20)) + body


def test_hwp5_records_and_control_chars():
    # 글자 + 조종문자(표 = 11, 8글자 자리) + 탭(9, 8글자 자리) + 문단 끝(13)
    text = "가나".encode("utf-16le") + struct.pack("<H", 11) + b"\0" * 14 + "다".encode("utf-16le") \
        + struct.pack("<H", 9) + b"\0" * 14 + "라".encode("utf-16le") + struct.pack("<H", 13)
    stream = _rec(66, b"\0" * 10) + _rec(docfile.PARA_TEXT, text) + _rec(docfile.PARA_TEXT, "마".encode("utf-16le"))
    got = [docfile.para_text(b) for t, b in docfile._records(stream) if t == docfile.PARA_TEXT]
    assert got == ["가나다 라\n", "마"]


def test_big_record_size_escape():
    body = "가".encode("utf-16le") * 3000  # 6000바이트 > 4095 → 크기를 뒤 4바이트에 따로 적는다
    raw = struct.pack("<I", docfile.PARA_TEXT | (0xFFF << 20)) + struct.pack("<I", len(body)) + body
    [(tag, b)] = list(docfile._records(raw))
    assert tag == docfile.PARA_TEXT and docfile.para_text(b) == "가" * 3000


def test_pdf(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    w = pypdf.PdfWriter()
    w.add_blank_page(100, 100)
    buf = io.BytesIO()
    w.write(buf)
    kind, text = docfile.extract(buf.getvalue())
    assert kind == "pdf" and text == ""  # 빈 쪽: 글자 없음 (수집기는 'empty'로 적는다)


def test_zip_reads_each_inner_file_with_korean_names():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("고시/둘째.hwpx", hwpx(["둘째 파일"]))
        z.writestr("고시/첫째.hwpx", hwpx(["첫째 파일"]))
        z.writestr("고시/그림.gif", b"GIF89a")  # 못 읽는 것은 건너뜀
    kind, text = docfile.extract(buf.getvalue())
    assert kind == "zip"
    assert text.index("[둘째.hwpx]") < text.index("둘째 파일") < text.index("[첫째.hwpx]") < text.index("첫째 파일")
    assert "gif" not in text


def test_zip_without_readable_files_is_skipped():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.gif", b"GIF89a")
    with pytest.raises(docfile.Unsupported, match="압축"):
        docfile.extract(buf.getvalue())


def test_hwpml_old_hangul_xml():
    xml = ('<?xml version="1.0" encoding="utf-8"?><HWPML><BODY><SECTION><P><TEXT><CHAR>제1조(목적)</CHAR>'
           '<CHAR> 이 고시는</CHAR></TEXT></P><P><TEXT><TABLE><CELL><PARALIST><P><TEXT><CHAR>칸</CHAR></TEXT></P>'
           '</PARALIST></CELL></TABLE></TEXT></P></SECTION></BODY></HWPML>').encode()
    kind, text = docfile.extract(xml)
    assert kind == "hwpml" and text.splitlines() == ["제1조(목적) 이 고시는", "칸"]


def test_broken_characters_are_removed():
    # 실제 한글 파일에서 짝 없는 글자 조각이 나와 저장이 멈췄던 실수 (2026-12)
    assert docfile.tidy("가\ud800나\x00다") == "가나다"
