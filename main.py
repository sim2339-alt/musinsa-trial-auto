import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "musinsa_state.json"
PROFILE_DIR = BASE_DIR / "musinsa_profile"
DUMPS_DIR = BASE_DIR / "dumps"
ACCOUNTS_PATH = BASE_DIR / "accounts.txt"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def load_config() -> dict:
    defaults = {
        "deny_categories": ["BEAUTY"],
        "deny_keywords": [],
        "preferred_sizes": ["L", "XL", "100", "105", "32", "33", "34", "FREE", "F"],
        "max_ratio": 0,
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            defaults.update({k: v for k, v in data.items() if not k.startswith("_")})
        except Exception:
            pass
    return defaults


def load_accounts() -> list[str]:
    if not ACCOUNTS_PATH.exists():
        return []
    lines = []
    for raw in ACCOUNTS_PATH.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s and not s.startswith("#"):
            lines.append(s)
    return lines


def get_login_status() -> dict:
    if not STATE_PATH.exists():
        return {"logged_in": False, "cookies": 0}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        cookies = data.get("cookies", [])
        musinsa_cookies = [
            c for c in cookies if "musinsa.com" in c.get("domain", "")
        ]
        has_auth = any(
            c.get("name", "").lower() in {"musinsa_uid", "atk", "rtk", "ms_login", "session"}
            or "auth" in c.get("name", "").lower()
            or "token" in c.get("name", "").lower()
            for c in musinsa_cookies
        )
        return {
            "logged_in": len(musinsa_cookies) > 0 and has_auth or len(musinsa_cookies) >= 5,
            "cookies": len(musinsa_cookies),
        }
    except Exception:
        return {"logged_in": False, "cookies": 0}


def _launch_context(p, headless: bool = False):
    browser = p.chromium.launch(
        headless=headless,
        args=["--disable-blink-features=AutomationControlled"],
    )
    kwargs = {
        "locale": "ko-KR",
        "timezone_id": "Asia/Seoul",
        "user_agent": UA,
        "viewport": {"width": 1280, "height": 900},
    }
    if STATE_PATH.exists():
        kwargs["storage_state"] = str(STATE_PATH)
    ctx = browser.new_context(**kwargs)
    orig_close = ctx.close

    def _close_both():
        try:
            orig_close()
        finally:
            try:
                browser.close()
            except Exception:
                pass

    ctx.close = _close_both
    return ctx


def run_login(login_id: str | None = None, timeout_sec: int = 300) -> dict:
    from playwright.sync_api import sync_playwright

    print("[로그인] 무신사 로그인 창을 엽니다...", flush=True)
    with sync_playwright() as p:
        ctx = _launch_context(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.musinsa.com/mypage", wait_until="domcontentloaded")
        time.sleep(2)
        if login_id:
            try:
                id_box = page.locator("input[type='text'], input[name*='id'], input[placeholder*='이메일'], input[placeholder*='통합계정']").first
                if id_box.is_visible(timeout=3000):
                    id_box.fill(login_id)
            except Exception:
                pass
        print("[로그인] 브라우저에서 로그인을 완료해 주세요. (로그인 완료 후 창을 닫아도 저장됩니다)", flush=True)
        start = time.time()
        logged_in = False
        while time.time() - start < timeout_sec:
            if page.is_closed():
                break
            try:
                cur_url = page.url
                if "member.one.musinsa.com" not in cur_url and "musinsa.com" in cur_url:
                    has_logout = page.evaluate(
                        """() => {
                            const t = document.body ? document.body.innerText : '';
                            return t.includes('로그아웃') || !!document.querySelector('a[href*="logout"], button[aria-label*="로그아웃"]');
                        }"""
                    )
                    if has_logout:
                        logged_in = True
                        print("[로그인] 로그인 확인됨! 2초 뒤 저장하고 닫습니다.", flush=True)
                        time.sleep(2)
                        break
            except Exception:
                pass
            time.sleep(1)
        try:
            ctx.storage_state(path=str(STATE_PATH))
        except Exception:
            pass
        ctx.close()
    print(f"[로그인] 완료 (상태: {'성공' if logged_in else '창 닫힘'})", flush=True)
    return {"logged_in": logged_in}


def _fetch_json_direct(url: str) -> dict | None:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept": "application/json, text/plain, */*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def fetch_preuser_events(max_pages: int = 5, use_browser_fallback: bool = True) -> list[dict]:
    cfg = load_config()
    deny_kw = [k.lower() for k in cfg.get("deny_keywords", [])]
    all_items: list[dict] = []

    # 1) 직접 JSON 요청 시도
    direct_ok = True
    for page_idx in range(max_pages):
        url = f"https://www.musinsa.com/preuser/main?page={page_idx}&size=50"
        data = _fetch_json_direct(url)
        if data is None:
            direct_ok = False
            break
        block = data.get("data", {})
        items = block.get("content", [])
        all_items.extend(items)
        if not block.get("hasNext"):
            break

    # 2) Cloudflare 403 시 Playwright 세션에서 www.musinsa.com 홈을 거쳐 JSON fetch
    if not direct_ok and use_browser_fallback:
        from playwright.sync_api import sync_playwright

        print("[목록] 로컬 브라우저 세션으로 체험단 목록을 불러옵니다...", flush=True)
        all_items = []
        with sync_playwright() as p:
            ctx = _launch_context(p, headless=False)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.musinsa.com/main/musinsa/recommend", wait_until="domcontentloaded")
            time.sleep(2)
            for page_idx in range(max_pages):
                res = page.evaluate(
                    f"""async () => {{
                        try {{
                            const r = await fetch('https://www.musinsa.com/preuser/main?page={page_idx}&size=50', {{
                                credentials: 'include',
                                headers: {{ 'Accept': 'application/json, text/plain, */*' }}
                            }});
                            const text = await r.text();
                            if (!r.ok) return {{ ok: false, status: r.status, preview: text.slice(0, 200) }};
                            try {{
                                return {{ ok: true, json: JSON.parse(text) }};
                            }} catch (e) {{
                                return {{ ok: false, status: r.status, preview: text.slice(0, 200) }};
                            }}
                        }} catch (e) {{
                            return {{ ok: false, status: 0, preview: String(e) }};
                        }}
                    }}"""
                )
                if not res or not res.get("ok"):
                    status = (res or {}).get("status")
                    preview = (res or {}).get("preview", "")
                    print(f"[목록 오류] page={page_idx} status={status} preview={preview}", flush=True)
                    if page_idx == 0:
                        ctx.close()
                        raise RuntimeError(f"목록 API 실패 (HTTP {status}): {preview[:120]}")
                    break
                block = (res.get("json") or {}).get("data", {})
                items = block.get("content", [])
                all_items.extend(items)
                if not block.get("hasNext"):
                    break
            try:
                ctx.storage_state(path=str(STATE_PATH))
            except Exception:
                pass
            ctx.close()

    results = []
    for item in all_items:
        if item.get("state") != "OPEN":
            continue
        name = item.get("name", "")
        brand_name = (item.get("brand") or {}).get("name", "")
        text_lower = f"{name} {brand_name}".lower()
        excluded_reason = next((kw for kw in deny_kw if kw in text_lower), None)
        rec = item.get("recruitmentCount") or 0
        app = item.get("applicantsCount") or 0
        ratio = round(app / rec, 1) if rec > 0 else 0
        results.append(
            {
                "id": item.get("id"),
                "name": name,
                "brand": brand_name,
                "startDate": item.get("startDate"),
                "endDate": item.get("endDate"),
                "recruitmentCount": rec,
                "applicantsCount": app,
                "ratio": ratio,
                "mainImage": item.get("mainImage"),
                "excluded_reason": excluded_reason,
                "url": f"https://www.musinsa.com/preuser/events/{item.get('id')}",
            }
        )
    return results


def run_inspect(event_id: int | None = None, timeout_sec: int = 300) -> str:
    from playwright.sync_api import sync_playwright

    DUMPS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = DUMPS_DIR / f"inspect_{ts}.json"
    network_logs: list[dict] = []
    dom_snapshots: list[dict] = []

    target_url = (
        f"https://www.musinsa.com/preuser/events/{event_id}"
        if event_id
        else "https://www.musinsa.com/preuser/main"
    )
    print(f"[수집] 브라우저를 엽니다: {target_url}", flush=True)
    print("[수집] 열린 브라우저에서 체험단 1건을 직접 클릭해 '브랜드 좋아요 -> 옵션 선택 -> 신청하기'까지 진행한 뒤 창을 닫아 주세요!", flush=True)

    with sync_playwright() as p:
        ctx = _launch_context(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        def on_request(req):
            if req.resource_type in {"xhr", "fetch"} and "musinsa.com" in req.url:
                entry = {
                    "ts": datetime.now().isoformat(timespec="seconds"),
                    "method": req.method,
                    "url": req.url,
                    "post_data": req.post_data[:2000] if req.post_data else None,
                }
                network_logs.append(entry)
                if req.method != "GET":
                    print(f"[API {req.method}] {req.url}", flush=True)

        def on_response(resp):
            if resp.request.resource_type in {"xhr", "fetch"} and "musinsa.com" in resp.url:
                try:
                    ct = resp.headers.get("content-type", "")
                    if "json" in ct:
                        body = resp.text()[:2000]
                        network_logs.append(
                            {
                                "ts": datetime.now().isoformat(timespec="seconds"),
                                "type": "response",
                                "status": resp.status,
                                "url": resp.url,
                                "body": body,
                            }
                        )
                except Exception:
                    pass

        page.on("request", on_request)
        page.on("response", on_response)
        page.goto(target_url, wait_until="domcontentloaded")

        start = time.time()
        last_url = ""
        while time.time() - start < timeout_sec:
            if page.is_closed():
                break
            try:
                cur_url = page.url
                if cur_url != last_url:
                    last_url = cur_url
                    time.sleep(1.5)
                    snap = page.evaluate(
                        """() => {
                            const els = Array.from(document.querySelectorAll('button, a, input, select, textarea'));
                            return els.slice(0, 120).map(el => ({
                                tag: el.tagName.toLowerCase(),
                                type: el.getAttribute('type'),
                                id: el.id || null,
                                name: el.getAttribute('name'),
                                cls: (el.className || '').toString().slice(0, 100),
                                text: (el.innerText || el.value || '').trim().slice(0, 60),
                                aria: el.getAttribute('aria-label'),
                                href: el.getAttribute('href'),
                            }));
                        }"""
                    )
                    dom_snapshots.append({"url": cur_url, "elements": snap})
                    print(f"[DOM 캡처] {cur_url} (요소 {len(snap)}개)", flush=True)
            except Exception:
                pass
            time.sleep(1)

        try:
            ctx.storage_state(path=str(STATE_PATH))
        except Exception:
            pass
        ctx.close()

    payload = {
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "network_logs": network_logs,
        "dom_snapshots": dom_snapshots,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[수집] 저장 완료: {out_path}", flush=True)
    return str(out_path)


def main():
    parser = argparse.ArgumentParser(description="무신사 체험단 자동화 CLI")
    parser.add_argument("--login", action="store_true", help="무신사 로그인 창 열기")
    parser.add_argument("--login-id", type=str, default=None, help="로그인 아이디 자동 입력")
    parser.add_argument("--list", action="store_true", help="진행 중 체험단 목록 출력")
    parser.add_argument("--inspect", action="store_true", help="응모 화면 DOM/네트워크 수집기 실행")
    parser.add_argument("--event-id", type=int, default=None, help="특정 체험단 ID로 바로 이동")
    args = parser.parse_args()

    if args.login:
        run_login(login_id=args.login_id)
    elif args.inspect:
        run_inspect(event_id=args.event_id)
    elif args.list:
        items = fetch_preuser_events()
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
