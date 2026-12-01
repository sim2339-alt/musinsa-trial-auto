import io
import os
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ZIP_URL = "https://github.com/sim2339-alt/musinsa-trial-auto/archive/refs/heads/main.zip"
KEEP_NAMES = {
    "config.json",
    "accounts.txt",
    "musinsa_state.json",
    "musinsa_profile",
    "dumps",
    "logs",
    ".git",
}


def update_from_github() -> int:
    print("[업데이트] GitHub 최신 버전을 내려받는 중...", flush=True)
    req = urllib.request.Request(ZIP_URL, headers={"User-Agent": "musinsa-trial-auto-updater"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()

    tmp_dir = BASE_DIR / "_update_tmp"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            zf.extractall(tmp_dir)
        roots = [p for p in tmp_dir.iterdir() if p.is_dir()]
        if not roots:
            raise RuntimeError("압축 파일 안에 폴더가 없습니다.")
        src_root = roots[0]

        updated = 0
        for item in src_root.iterdir():
            if item.name in KEEP_NAMES:
                continue
            dst = BASE_DIR / item.name
            if item.is_dir():
                if dst.exists():
                    shutil.rmtree(dst, ignore_errors=True)
                shutil.copytree(item, dst)
            else:
                shutil.copy2(item, dst)
            updated += 1
        print(f"[업데이트] 완료! ({updated}개 항목 갱신, 설정·로그인 정보 유지됨)", flush=True)
        return updated
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    try:
        update_from_github()
        print("2초 뒤 창이 자동으로 닫힙니다...", flush=True)
        time.sleep(2)
    except Exception as exc:
        print(f"[오류] 업데이트 실패: {exc}", flush=True)
        input("엔터를 누르면 닫힙니다...")
        raise SystemExit(1)
