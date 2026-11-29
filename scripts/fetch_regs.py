"""규정 원본 90건을 알리오(공공기관 경영정보 공개시스템)에서 내려받는다.

  uv run python scripts/fetch_regs.py
목록: data/regulations/다운로드목록.json (수집 시점의 개정본)
결과: data/regulations/{규정명_고유번호}/{파일명}. 이미 있는 파일은 건너뛴다. 원본은 git에 올리지 않는다.
알리오의 첨부 내려받기 주소를 그대로 쓴다. 요청 사이 0.5초 쉰다.
"""

import io
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "regulations"
LIST = DEST / "다운로드목록.json"


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "regulation-fetcher"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def from_bundle(body: bytes, filename: str) -> bytes:
    """개정판 묶음(ZIP)으로 내려오는 첨부에서 목록의 파일을 꺼낸다. HWPX는 그 자체가 ZIP이라 그대로 둔다."""
    if not body.startswith(b"PK") or filename.lower().endswith(".hwpx"):
        return body
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        for info in z.infolist():
            # UTF-8 표시가 없는 이름은 zipfile이 CP437로 읽는다. 실제로는 CP949
            name = info.filename if info.flag_bits & 0x800 else info.filename.encode("cp437").decode("cp949", "replace")
            if name.rsplit("/", 1)[-1] == filename:
                return z.read(info)
    raise OSError("압축 파일 안에 목록의 파일이 없음")


def fetch(entries: list[dict], dest: Path = DEST, get=download, pause: float = 0.5) -> tuple[int, int, list[tuple[str, str]]]:
    """(받은 수, 건너뛴 수, [(규정명, 실패 이유)])"""
    done = skipped = 0
    failed = []
    for e in entries:
        if any(Path(e[k]).name != e[k] or e[k] in ("", "..") for k in ("folder", "filename")):
            raise ValueError(f"목록의 폴더 · 파일 이름이 올바르지 않습니다: {e['regulation']}")
        path = dest / e["folder"] / e["filename"]
        if path.is_file():
            skipped += 1
            continue
        try:
            body = get(e["downloadUrl"])
            if not body or body.lstrip()[:1] == b"<":   # 오류 안내 페이지를 문서로 저장하지 않는다
                raise OSError("문서가 아닌 응답")
            body = from_bundle(body, e["filename"])
        except (OSError, zipfile.BadZipFile) as exc:
            failed.append((e["regulation"], str(exc)))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".part")
        temp.write_bytes(body)
        temp.replace(path)
        done += 1
        time.sleep(pause)
    return done, skipped, failed


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    done, skipped, failed = fetch(json.loads(LIST.read_text(encoding="utf-8")))
    print(f"받음 {done}건, 이미 있음 {skipped}건, 실패 {len(failed)}건")
    for name, why in failed:
        print(f"  실패: {name} ({why})")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
