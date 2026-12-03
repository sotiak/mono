import zipfile
from pathlib import Path

import pytest

from common import fetch


def test_verify_inputs_checks_lock_and_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = {"iosevka": {"version": "1"}}
    monkeypatch.setattr(fetch, "_sources", lambda: sources)
    expected = fetch._expected_files()
    assert len(expected) == 11

    with pytest.raises(ValueError, match="lock"):
        fetch.verify_inputs(tmp_path)
    (tmp_path / ".lock").write_text(fetch._source_digest(sources))
    with pytest.raises(ValueError, match="Missing inputs"):
        fetch.verify_inputs(tmp_path)
    for name in expected:
        (tmp_path / name).touch()
    fetch.verify_inputs(tmp_path)

    sources["iosevka"]["version"] = "2"
    with pytest.raises(ValueError, match="lock"):
        fetch.verify_inputs(tmp_path)


def test_biz_extracts_ttfs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = tmp_path / "fixture.zip"
    with zipfile.ZipFile(archive, "w") as files:
        for name in ("BIZUDGothic-Regular.ttf", "BIZUDGothic-Bold.ttf"):
            files.writestr(name, b"font")

    def download(url: str, dest: Path, source: object) -> None:
        dest.write_bytes(archive.read_bytes())

    monkeypatch.setattr(fetch, "_download", download)
    fetch._fetch_biz({"url": "https://example.test"}, tmp_path, tmp_path)
    for name in ("BIZUDGothic-Regular.ttf", "BIZUDGothic-Bold.ttf"):
        assert (tmp_path / name).read_bytes() == b"font"


def test_mplus_downloads_vf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def download(url: str, dest: Path, source: object) -> None:
        dest.write_bytes(b"font")

    monkeypatch.setattr(fetch, "_download", download)
    fetch._fetch_mplus({"url": "https://example.test"}, tmp_path, tmp_path)
    assert (tmp_path / "MPLUS1-VF.ttf").read_bytes() == b"font"


def test_noto_downloads_vf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def download(url: str, dest: Path, source: object) -> None:
        dest.write_bytes(b"font")

    monkeypatch.setattr(fetch, "_download", download)
    fetch._fetch_noto({"url": "https://example.test"}, tmp_path, tmp_path)
    assert (tmp_path / "NotoSansMono-VF.ttf").read_bytes() == b"font"
