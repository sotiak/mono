from pathlib import Path

import pytest

from common import fetch


def test_verify_inputs_checks_lock_and_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = {"notojp": {"version": "1"}}
    monkeypatch.setattr(fetch, "_sources", lambda: sources)
    expected = fetch._expected_files()
    assert len(expected) == 8

    with pytest.raises(ValueError, match="lock"):
        fetch.verify_inputs(tmp_path)
    (tmp_path / ".lock").write_text(fetch._source_digest(sources))
    with pytest.raises(ValueError, match="Missing inputs"):
        fetch.verify_inputs(tmp_path)
    for name in expected:
        (tmp_path / name).touch()
    fetch.verify_inputs(tmp_path)

    sources["notojp"]["version"] = "2"
    with pytest.raises(ValueError, match="lock"):
        fetch.verify_inputs(tmp_path)


def test_notojp_downloads_vf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def download(url: str, dest: Path, source: object) -> None:
        dest.write_bytes(b"font")

    monkeypatch.setattr(fetch, "_download", download)
    fetch._fetch_notojp({"url": "https://example.test"}, tmp_path, tmp_path)
    assert (tmp_path / "NotoSansJP-VF.ttf").read_bytes() == b"font"


def test_mplus3_downloads_vf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def download(url: str, dest: Path, source: object) -> None:
        dest.write_bytes(b"font")

    monkeypatch.setattr(fetch, "_download", download)
    fetch._fetch_mplus3({"url": "https://example.test"}, tmp_path, tmp_path)
    assert (tmp_path / "MPLUS3-VF.ttf").read_bytes() == b"font"


def test_noto_downloads_vf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def download(url: str, dest: Path, source: object) -> None:
        dest.write_bytes(b"font")

    monkeypatch.setattr(fetch, "_download", download)
    fetch._fetch_noto({"url": "https://example.test"}, tmp_path, tmp_path)
    assert (tmp_path / "NotoSansMono-VF.ttf").read_bytes() == b"font"


def test_xproto_downloads_ttf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def download(url: str, dest: Path, source: object) -> None:
        dest.write_bytes(b"font")

    monkeypatch.setattr(fetch, "_download", download)
    fetch._fetch_xproto({"url": "https://example.test"}, tmp_path, tmp_path, "0xProto-Bold.ttf")
    assert (tmp_path / "0xProto-Bold.ttf").read_bytes() == b"font"
