import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture(scope="session")
def con(tmp_path_factory):
    """data/samples(실제 API 응답 5건씩)로 만든 시험용 검색 파일."""
    import build_db
    from hff.search import open_db

    d = tmp_path_factory.mktemp("db")
    xz = d / "hff.sqlite.xz"
    build_db.build(build_db.load_samples(), d / "built.sqlite")
    import lzma
    xz.write_bytes(lzma.compress((d / "built.sqlite").read_bytes()))
    return open_db(xz, d / "hff.sqlite")
