import json
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import main as musinsa_main

BASE_DIR = Path(__file__).resolve().parent
PORT = 8766

_LOCK = threading.Lock()
_CURRENT_PROC: subprocess.Popen | None = None
_LOGS: list[str] = []
_EVENTS_CACHE: list[dict] = []


def _append_log(line: str):
    with _LOCK:
        _LOGS.append(line.rstrip())
        if len(_LOGS) > 300:
            del _LOGS[: len(_LOGS) - 300]


def _run_subprocess(args: list[str]):
    global _CURRENT_PROC
    with _LOCK:
        if _CURRENT_PROC and _CURRENT_PROC.poll() is None:
            return False, "이미 다른 작업이 실행 중입니다."
        _LOGS.clear()
        _LOGS.append(f"[시작] {' '.join(args)}")
        proc = subprocess.Popen(
            [sys.executable, "-u", str(BASE_DIR / "main.py"), *args],
            cwd=str(BASE_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        _CURRENT_PROC = proc

    def reader():
        assert proc.stdout is not None
        for line in proc.stdout:
            _append_log(line)
        rc = proc.wait()
        _append_log(f"[종료] 코드 {rc}")

    threading.Thread(target=reader, daemon=True).start()
    return True, "시작했습니다."


HTML_PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>무신사 체험단 조종판</title>
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 0; background: #f6f7f9; color: #111; }
  .wrap { max-width: 1080px; margin: 24px auto; padding: 0 16px; }
  .card { background: #fff; border-radius: 14px; padding: 18px 20px; box-shadow: 0 2px 10px rgba(0,0,0,.05); margin-bottom: 16px; }
  h1 { font-size: 20px; margin: 0 0 8px; display: flex; align-items: center; gap: 10px; }
  .badge { font-size: 12px; padding: 4px 10px; border-radius: 999px; font-weight: 600; }
  .ok { background: #e6f6ec; color: #117a37; }
  .warn { background: #fff3e0; color: #b45309; }
  .row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  button { border: 0; border-radius: 10px; padding: 10px 16px; font-size: 14px; font-weight: 600; cursor: pointer; background: #111; color: #fff; }
  button.sec { background: #eceef2; color: #111; }
  button.blue { background: #2563eb; color: #fff; }
  button.red { background: #dc2626; color: #fff; }
  button:disabled { opacity: .5; cursor: not-allowed; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 12px; }
  th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid #eee; vertical-align: middle; }
  th { color: #555; font-weight: 600; }
  .thumb { width: 44px; height: 44px; object-fit: cover; border-radius: 8px; background: #f0f0f0; }
  .muted { color: #666; font-size: 12px; }
  pre { background: #111827; color: #e5e7eb; padding: 12px; border-radius: 10px; font-size: 12px; max-height: 240px; overflow: auto; margin: 10px 0 0; white-space: pre-wrap; }
</style>
</head>
<body>
<div class="wrap">
  <div class="card">
    <h1>👟 무신사 체험단 조종판 <span id="loginBadge" class="badge warn">확인 중...</span></h1>
    <div class="row">
      <button onclick="openLogin()">1. 무신사 로그인 창 열기</button>
      <button class="blue" onclick="loadEvents()">2. 진행 중 체험단 불러오기</button>
      <button class="sec" onclick="startInspect()">🔍 1회용 응모 화면·API 구조 수집</button>
      <button class="red" onclick="stopProc()">중단</button>
      <label style="margin-left:auto; font-size:13px;"><input type="checkbox" id="hideExcluded" checked onchange="renderEvents()"> 제외 키워드 숨기기</label>
    </div>
    <p class="muted" style="margin:10px 0 0;">최초 1회: [🔍 1회용 응모 화면·API 구조 수집]을 누른 뒤 열린 브라우저에서 체험단 1건을 직접 신청해 보시면 <code>dumps/</code> 폴더에 기록이 저장됩니다. 그 파일을 피클에 올려 주시면 자동 신청까지 바로 연결해 드려요!</p>
  </div>

  <div class="card">
    <div class="row" style="justify-content:space-between;">
      <strong>실행 로그</strong>
      <span id="procState" class="muted">대기 중</span>
    </div>
    <pre id="logBox">아직 실행된 작업이 없습니다.</pre>
  </div>

  <div class="card">
    <div class="row" style="justify-content:space-between;">
      <strong>진행 중 체험단 <span id="evCount" class="muted"></span></strong>
    </div>
    <table>
      <thead>
        <tr>
          <th>사진</th>
          <th>브랜드 / 상품명</th>
          <th>모집 / 응모</th>
          <th>경쟁률</th>
          <th>대상 / 신청 사이즈</th>
          <th>마감</th>
          <th>동작</th>
        </tr>
      </thead>
      <tbody id="evBody">
        <tr><td colspan="7" class="muted">[2. 진행 중 체험단 불러오기]를 눌러 주세요.</td></tr>
      </tbody>
    </table>
  </div>
</div>

<script>
let eventsData = [];
let wasRunning = false;

async function api(path, method='GET', body=null) {
  const opt = { method, headers: {} };
  if (body) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  return await r.json();
}

async function refreshStatus() {
  const s = await api('/api/status');
  const b = document.getElementById('loginBadge');
  b.textContent = s.logged_in ? '로그인됨 (' + s.cookies + ' 쿠키)' : '로그인 필요';
  b.className = 'badge ' + (s.logged_in ? 'ok' : 'warn');
  document.getElementById('procState').textContent = s.running ? '실행 중...' : '대기 중';
  if (s.logs && s.logs.length) {
    const box = document.getElementById('logBox');
    box.textContent = s.logs.join('\\n');
    box.scrollTop = box.scrollHeight;
  }
  if (wasRunning && !s.running) {
    await fetchCachedEvents();
  }
  wasRunning = !!s.running;
}

async function openLogin() {
  const r = await api('/api/login', 'POST');
  if (!r.ok) alert(r.message);
}

async function startInspect(eventId=null) {
  const r = await api('/api/inspect', 'POST', { event_id: eventId });
  if (!r.ok) alert(r.message);
}

async function stopProc() {
  await api('/api/stop', 'POST');
}

async function fetchCachedEvents() {
  const r = await api('/api/events');
  if (r.ok && Array.isArray(r.events)) {
    eventsData = r.events;
    renderEvents();
  }
}

async function loadEvents() {
  document.getElementById('evBody').innerHTML = '<tr><td colspan="7" class="muted">목록 불러오기 실행 중... 위 실행 로그와 열린 Chrome 창을 확인해 주세요.</td></tr>';
  const r = await api('/api/list', 'POST');
  if (!r.ok) {
    alert(r.message || '실행 실패');
  }
}

function sizeLabel(e) {
  const map = { men: '남성', women: '여성', kids: '키즈' };
  if (!e.suggested_size) return '';
  return (map[e.target] || e.target || '') + ' ' + e.suggested_size + (e.size_assumed ? ' (남성가정)' : '');
}

function renderEvents() {
  const hideEx = document.getElementById('hideExcluded').checked;
  const rows = hideEx ? eventsData.filter(e => !e.excluded_reason) : eventsData;
  document.getElementById('evCount').textContent = `(${rows.length}건 / 전체 ${eventsData.length}건)`;
  if (!rows.length) {
    document.getElementById('evBody').innerHTML = '<tr><td colspan="7" class="muted">표시할 체험단이 없습니다.</td></tr>';
    return;
  }
  document.getElementById('evBody').innerHTML = rows.map(e => `
    <tr>
      <td><img class="thumb" src="${e.mainImage || ''}" alt=""></td>
      <td>
        <div><strong>${e.brand || ''}</strong> ${e.name}</div>
        ${e.excluded_reason ? `<div class="muted">제외 키워드: ${e.excluded_reason}</div>` : ''}
      </td>
      <td>${e.recruitmentCount}명 / ${e.applicantsCount}명</td>
      <td>${e.ratio}:1</td>
      <td>${sizeLabel(e)}</td>
      <td>${e.endDate || ''}</td>
      <td><button class="sec" onclick="startInspect(${e.id})">구조 수집</button></td>
    </tr>
  `).join('');
}

setInterval(refreshStatus, 1500);
refreshStatus();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, obj: dict, status: int = 200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/status":
            st = musinsa_main.get_login_status()
            with _LOCK:
                running = _CURRENT_PROC is not None and _CURRENT_PROC.poll() is None
                logs = list(_LOGS)
            self._send_json({**st, "running": running, "logs": logs})
        elif path == "/api/events":
            cache_path = BASE_DIR / "dumps" / "events_cache.json"
            if cache_path.exists():
                try:
                    events = json.loads(cache_path.read_text(encoding="utf-8"))
                    self._send_json({"ok": True, "events": events})
                    return
                except Exception as exc:
                    self._send_json({"ok": False, "message": str(exc)}, status=500)
                    return
            self._send_json({"ok": True, "events": []})
        else:
            self._send_json({"ok": False, "message": "not found"}, status=404)

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {}

        if path == "/api/login":
            accounts = musinsa_main.load_accounts()
            args = ["--login"]
            if accounts:
                args.extend(["--login-id", accounts[0]])
            ok, msg = _run_subprocess(args)
            self._send_json({"ok": ok, "message": msg})
        elif path == "/api/list":
            cache_path = BASE_DIR / "dumps" / "events_cache.json"
            ok, msg = _run_subprocess(["--list", "--out", str(cache_path)])
            self._send_json({"ok": ok, "message": msg})
        elif path == "/api/inspect":
            args = ["--inspect"]
            if payload.get("event_id"):
                args.extend(["--event-id", str(int(payload["event_id"]))])
            ok, msg = _run_subprocess(args)
            self._send_json({"ok": ok, "message": msg})
        elif path == "/api/stop":
            with _LOCK:
                if _CURRENT_PROC and _CURRENT_PROC.poll() is None:
                    _CURRENT_PROC.terminate()
                    _LOGS.append("[중단] 사용자 요청으로 중단했습니다.")
            self._send_json({"ok": True})
        else:
            self._send_json({"ok": False, "message": "not found"}, status=404)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"무신사 체험단 조종판 실행 중: {url}", flush=True)
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
