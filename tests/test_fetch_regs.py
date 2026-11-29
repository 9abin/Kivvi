"""규정 원본 내려받기 (scripts/fetch_regs.py). 알리오에 접속하지 않는다."""
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_regs  # noqa: E402

ENTRY = {"regulation": "가규정", "folder": "가규정_1", "filename": "10_가규정.hwp", "downloadUrl": "https://alio.go.kr/download/rulefiledown.json?fileNo=10"}


def test_downloads_into_regulation_folder_and_skips_existing(tmp_path):
    calls = []

    def get(url):
        calls.append(url)
        return b"\xd0\xcf\x11\xe0data"

    assert fetch_regs.fetch([ENTRY], tmp_path, get=get, pause=0) == (1, 0, [])
    assert (tmp_path / "가규정_1" / "10_가규정.hwp").read_bytes() == b"\xd0\xcf\x11\xe0data"
    assert fetch_regs.fetch([ENTRY], tmp_path, get=get, pause=0) == (0, 1, [])
    assert calls == [ENTRY["downloadUrl"]]


@pytest.mark.parametrize("body", [b"", b"  <!DOCTYPE html><html>error</html>"])
def test_error_page_is_not_saved(tmp_path, body):
    done, skipped, failed = fetch_regs.fetch([ENTRY], tmp_path, get=lambda url: body, pause=0)
    assert (done, skipped) == (0, 0) and failed[0][0] == "가규정"
    assert not (tmp_path / "가규정_1" / "10_가규정.hwp").exists()


def test_one_failure_does_not_stop_the_rest(tmp_path):
    second = ENTRY | {"regulation": "나규정", "folder": "나규정_2"}

    def get(url, seen=[]):
        seen.append(url)
        if len(seen) == 1:
            raise OSError("timeout")
        return b"ok"

    done, _, failed = fetch_regs.fetch([ENTRY, second], tmp_path, get=get, pause=0)
    assert done == 1 and [f[0] for f in failed] == ["가규정"]


def test_names_that_leave_the_folder_are_refused(tmp_path):
    with pytest.raises(ValueError):
        fetch_regs.fetch([ENTRY | {"filename": "../x.hwp"}], tmp_path, get=lambda url: b"ok", pause=0)


class Cp949Info(zipfile.ZipInfo):
    def _encodeFilenameFlags(self):
        return self.filename.encode("cp949"), self.flag_bits & ~0x800


def bundle(members):
    """알리오의 묶음 첨부처럼, 파일 이름을 UTF-8 표시 없이 CP949로 적은 ZIP"""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, body in members:
            z.writestr(Cp949Info(name), body)
    return out.getvalue()


def test_bundle_response_yields_the_listed_file(tmp_path):
    entry = ENTRY | {"filename": "규정.pdf"}
    body = bundle([("옛날.hwp", b"old"), ("규정.pdf", b"%PDF new")])
    assert fetch_regs.fetch([entry], tmp_path, get=lambda url: body, pause=0)[0] == 1
    assert (tmp_path / "가규정_1" / "규정.pdf").read_bytes() == b"%PDF new"


def test_bundle_without_the_listed_file_fails(tmp_path):
    body = bundle([("옛날.hwp", b"old")])
    done, _, failed = fetch_regs.fetch([ENTRY], tmp_path, get=lambda url: body, pause=0)
    assert done == 0 and "압축" in failed[0][1]


def test_hwpx_is_a_zip_and_is_kept_as_is(tmp_path):
    entry = ENTRY | {"filename": "10_가규정.hwpx"}
    body = bundle([("옛날.hwp", b"inner")])
    assert fetch_regs.fetch([entry], tmp_path, get=lambda url: body, pause=0)[0] == 1
    assert (tmp_path / "가규정_1" / "10_가규정.hwpx").read_bytes() == body
