"""dumps/inspect_*.json 분석기 — 응모(신청) 후보 요청을 표로 뽑아 준다.

`main.py --inspect` 로 모은 기록(권장)과 Chrome 개발자도구의 HAR 내보내기를 모두 읽는다.

    python inspect_parser.py                      # dumps/inspect_*.json 전부
    python inspect_parser.py dumps/inspect_1.json  # 파일 지정
    python inspect_parser.py --dir dumps --top 3 --out dumps/report.md

출력은 마크다운 표 두 개다.
  1) 유력 후보 Top N — `preuser` · `apply/entry` · `event` 키워드와 바디 필드로 점수를 매긴 순위
  2) 전체 후보 — POST/PUT/PATCH 요청 전부 (URL, 메서드, 주요 헤더, 바디 필드, 응답 상태)

공개된 자료로 확인한 무신사 체험단 구조(`/preuser/events/{id}` JSON, products[].optionItems[],
registrationPolicy.minimumMemberLevel)를 점수에 반영한다. 신청 POST 엔드포인트 자체는
공개 자료가 없으므로, 실제 경로는 이 표의 1순위 후보로 확정한다.

주의: 쿠키·인증 헤더·토큰 값은 마스킹해서 출력한다. 원문은 출력하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DUMPS_DIR = BASE_DIR / "dumps"

TARGET_METHODS = {"POST", "PUT", "PATCH"}

SECRET_WORDS = (
    "cookie", "authorization", "token", "secret", "password", "passwd",
    "session", "otp", "csrf", "xsrf",
)

# 화면에는 이 헤더들만 남긴다(나머지는 노이즈).
KEEP_HEADERS = {
    "content-type", "accept", "origin", "referer", "user-agent",
    "x-requested-with", "x-device-info", "x-client-version",
}

# 광고·분석·모니터링 요청은 후보에서 감점한다.
NOISE_HINTS = (
    "analytics", "beacon", "googletagmanager", "google-analytics", "doubleclick",
    "adservice", "/ads/", "sentry", "/stats", "pixel", "collect", "braze",
    "amplitude", "datadog", "tiktok", "facebook", "criteo", "wcs", "utm_",
    "tracking", "/track", "monitoring", "abtest", "impression",
)

# (정규식, 가점, 표에 보일 이름) — URL(path+query) 기준
URL_SCORES = (
    (re.compile(r"preuser"), 60, "preuser 경로"),
    (re.compile(r"(apply|application|entry|entries|regist|participat|join|신청)"), 25, "apply/entry"),
    (re.compile(r"(event|goods|product)"), 12, "event/goods"),
    (re.compile(r"(option|size)"), 8, "option/size"),
    (re.compile(r"(api\.|/api/|api2)"), 6, "api"),
)

# 바디 필드 이름에 이 키워드가 있으면 신청 요청일 가능성이 높다.
BODY_SCORE_KEYS = (
    "eventid", "event_id", "eventno", "productid", "goodsno", "goodsno",
    "optionitemno", "optionno", "optionvalue", "size", "sizecode",
    "activityno", "applyno", "entryno", "preusereventid",
)


# ---------------------------------------------------------------------------
# 값 정리 도우미
# ---------------------------------------------------------------------------
def _is_secret(name: str) -> bool:
    low = (name or "").lower()
    return any(word in low for word in SECRET_WORDS)


def _short(value, limit: int = 60) -> str:
    if value is None:
        return ""
    text = str(value).replace("\n", " ").replace("\r", " ").strip()
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def _cell(value, limit: int = 60) -> str:
    """마크다운 표 한 칸에 넣을 수 있게 정리한다."""
    text = _short(value, limit).replace("|", "\\|")
    return text or "-"


def mask_headers(headers: dict) -> dict:
    """민감한 헤더 값은 지우고 보여 줄 헤더만 남긴다."""
    kept = {}
    for name, value in (headers or {}).items():
        low = str(name).lower()
        if _is_secret(low):
            kept[name] = "***"
            continue
        if low in KEEP_HEADERS or low.startswith("x-"):
            kept[name] = _short(value, 80)
    return kept


def parse_headers(raw) -> dict:
    if isinstance(raw, dict):
        return {str(k): "" if v is None else str(v) for k, v in raw.items()}
    if isinstance(raw, list):
        out = {}
        for item in raw:
            if isinstance(item, dict) and item.get("name"):
                out[str(item["name"])] = str(item.get("value", ""))
        return out
    return {}


# ---------------------------------------------------------------------------
# 바디 파싱
# ---------------------------------------------------------------------------
def parse_body(body: str | None, content_type: str = "") -> dict:
    """JSON / form-urlencoded 바디를 평평한 dict 로 만든다 (중첩은 점 표기)."""
    if not body:
        return {}
    text = body.strip()
    if not text:
        return {}
    ct = (content_type or "").lower()
    if text[0] in "{[":
        try:
            return flatten(json.loads(text))
        except Exception:
            pass
    if "form-urlencoded" in ct or ("=" in text and "&" in text):
        try:
            pairs = parse_qsl(text, keep_blank_values=True)
            if pairs:
                return {k: _short(v, 60) for k, v in pairs}
        except Exception:
            pass
    return {"(raw)": _short(text, 160)}


def flatten(obj, prefix: str = "", depth: int = 0) -> dict:
    out: dict = {}
    if depth > 3:
        if prefix:
            out[prefix] = "…"
        return out
    if isinstance(obj, dict):
        if not obj and prefix:
            out[prefix] = "{}"
        for key, value in obj.items():
            name = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, (dict, list)):
                out.update(flatten(value, name, depth + 1))
            else:
                out[name] = "***" if _is_secret(name) else _short(value, 60)
    elif isinstance(obj, list):
        if not obj and prefix:
            out[prefix] = "[]"
        for idx, value in enumerate(obj[:5]):
            name = f"{prefix}[{idx}]"
            if isinstance(value, (dict, list)):
                out.update(flatten(value, name, depth + 1))
            else:
                out[name] = _short(value, 60)
    else:
        out[prefix or "(raw)"] = _short(obj, 60)
    return out


# ---------------------------------------------------------------------------
# 덤프 읽기
# ---------------------------------------------------------------------------
def _entry(source: Path, method, url, headers=None, body=None, content_type="",
           status=None, response_body=None) -> dict:
    return {
        "source": source.name,
        "method": (method or "").upper(),
        "url": url or "",
        "headers": parse_headers(headers),
        "body": body,
        "content_type": content_type or "",
        "status": status,
        "response_body": response_body,
    }


def _from_inspect_dump(data: dict, source: Path) -> list[dict]:
    """main.py --inspect 가 만든 {"network_logs": [...]} 형식."""
    logs = data.get("network_logs") or []
    requests: list[dict] = []
    responses: list[dict] = []
    for log in logs:
        if not isinstance(log, dict):
            continue
        if log.get("method"):
            requests.append(log)
        elif log.get("type") == "response" or "status" in log:
            responses.append(log)

    used: set[int] = set()
    entries = []
    for req in requests:
        status, resp_body = req.get("status"), req.get("response")
        for idx, resp in enumerate(responses):
            if idx in used:
                continue
            if resp.get("url") == req.get("url"):
                used.add(idx)
                status = resp.get("status", status)
                resp_body = resp.get("body", resp_body)
                break
        headers = req.get("headers") or {}
        ctype = ""
        for name, value in parse_headers(headers).items():
            if name.lower() == "content-type":
                ctype = value
                break
        entries.append(
            _entry(
                source,
                req.get("method"),
                req.get("url"),
                headers=headers,
                body=req.get("post_data") or req.get("body") or req.get("postData"),
                content_type=req.get("content_type") or ctype,
                status=status,
                response_body=resp_body,
            )
        )
    return entries


def _from_har(data: dict, source: Path) -> list[dict]:
    """Chrome 개발자도구 '모든 콘텐츠를 HAR로 저장' 형식."""
    entries = []
    for raw in ((data.get("log") or {}).get("entries") or []):
        req = raw.get("request") or {}
        resp = raw.get("response") or {}
        post = req.get("postData") or {}
        content = resp.get("content") or {}
        entries.append(
            _entry(
                source,
                req.get("method"),
                req.get("url"),
                headers=req.get("headers"),
                body=post.get("text"),
                content_type=post.get("mimeType") or "",
                status=resp.get("status"),
                response_body=content.get("text"),
            )
        )
    return entries


def load_dump(path: Path) -> list[dict]:
    """덤프 한 파일을 정규화된 요청 목록으로 바꾼다."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return [
            _entry(path, item.get("method"), item.get("url"),
                   headers=item.get("headers"), body=item.get("post_data") or item.get("body"),
                   status=item.get("status"), response_body=item.get("response"))
            for item in data if isinstance(item, dict)
        ]
    if not isinstance(data, dict):
        return []
    if "log" in data and isinstance(data["log"], dict):
        return _from_har(data, path)
    if "network_logs" in data:
        return _from_inspect_dump(data, path)
    if isinstance(data.get("requests"), list):
        return [
            _entry(path, item.get("method"), item.get("url"),
                   headers=item.get("headers"), body=item.get("post_data") or item.get("body"),
                   status=item.get("status"), response_body=item.get("response"))
            for item in data["requests"] if isinstance(item, dict)
        ]
    if isinstance(data.get("entries"), list):
        merged = {"log": {"entries": []}}
        for item in data["entries"]:
            if isinstance(item, dict):
                merged["log"]["entries"].append(item)
        return _from_har(merged, path)
    return []


# ---------------------------------------------------------------------------
# 점수 계산
# ---------------------------------------------------------------------------
def score_request(entry: dict) -> tuple[int, list[str]]:
    url = entry.get("url") or ""
    try:
        parts = urlsplit(url)
        target = f"{parts.path}?{parts.query}" if parts.query else parts.path
    except Exception:
        target = url
    low = target.lower()
    score = 0
    reasons: list[str] = []

    for pattern, points, label in URL_SCORES:
        if pattern.search(low):
            score += points
            reasons.append(label)

    if any(hint in low for hint in NOISE_HINTS):
        score -= 40
        reasons.append("광고·분석 요청")

    fields = parse_body(entry.get("body"), entry.get("content_type"))
    entry["fields"] = fields
    field_keys = " ".join(fields.keys()).lower()
    hit_keys = [k for k in BODY_SCORE_KEYS if k in field_keys]
    if hit_keys:
        score += 15
        reasons.append("body:" + ",".join(sorted(set(hit_keys))[:3]))

    status = entry.get("status")
    if isinstance(status, int) and 200 <= status < 300:
        score += 5
        reasons.append(f"status:{status}")

    if (entry.get("method") or "") not in TARGET_METHODS:
        score -= 100
        reasons.append("GET 등 비대상 메서드")

    return score, reasons


def collect_candidates(paths: list[Path]) -> tuple[list[dict], list[str]]:
    """파일들을 읽어 후보(POST/PUT/PATCH) 목록과 경고를 돌려준다."""
    candidates: list[dict] = []
    warnings: list[str] = []
    for path in paths:
        try:
            entries = load_dump(path)
        except Exception as exc:
            warnings.append(f"{path.name}: 읽기 실패 ({exc})")
            continue
        for entry in entries:
            if entry.get("method") not in TARGET_METHODS:
                continue
            score, reasons = score_request(entry)
            entry["score"] = score
            entry["reasons"] = reasons
            candidates.append(entry)
    candidates.sort(key=lambda e: (-e["score"], e.get("url") or ""))
    for rank, cand in enumerate(candidates, start=1):
        cand["rank"] = rank
    return candidates, warnings


def dom_hints(paths: list[Path], limit: int = 12) -> list[str]:
    """덤프의 DOM 스냅샷에서 신청·사이즈 관련 요소 문구를 뽑는다 (보조 정보)."""
    words = ("신청", "사이즈", "옵션", "동의", "응모", "체험")
    seen: list[str] = []
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        snapshots = data.get("dom_snapshots") if isinstance(data, dict) else None
        for snap in snapshots or []:
            for el in (snap or {}).get("elements") or []:
                text = (el.get("text") or "").strip()
                if not text or not any(w in text for w in words):
                    continue
                label = f"[{el.get('tag', '?')}] {text}"
                if label not in seen:
                    seen.append(label)
                if len(seen) >= limit:
                    return seen
    return seen


# ---------------------------------------------------------------------------
# 마크다운 출력
# ---------------------------------------------------------------------------
def _headers_text(headers: dict) -> str:
    kept = mask_headers(headers)
    if not kept:
        return "-"
    order = ["Content-Type", "Accept", "Origin", "Referer", "User-Agent"]
    ordered = [k for k in order if k in kept] + [k for k in kept if k not in order]
    parts = [f"{k}: {_cell(kept[k], 40)}" for k in ordered[:4]]
    return "<br>".join(parts)


def _fields_text(fields: dict, limit: int = 5) -> str:
    if not fields:
        return "-"
    parts = [f"{_cell(k, 30)}={_cell(v, 24)}" for k, v in list(fields.items())[:limit]]
    if len(fields) > limit:
        parts.append(f"…외 {len(fields) - limit}개")
    return "<br>".join(parts)


def _status_text(entry: dict) -> str:
    status = entry.get("status")
    if status is None:
        return "-"
    body = entry.get("response_body")
    if body:
        return f"{status} · {_cell(body, 40)}"
    return str(status)


def render_markdown(candidates: list[dict], paths: list[Path], warnings: list[str],
                    top: int = 5) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 체험단 신청 후보 요청 분석",
        "",
        f"- 분석 시각: {now}",
        f"- 입력 파일: {len(paths)}개" + (f" ({', '.join(p.name for p in paths[:5])}"
                                          + (" 외" if len(paths) > 5 else "") + ")" if paths else ""),
        f"- POST/PUT/PATCH 후보: {len(candidates)}건",
        "",
    ]
    for warning in warnings:
        lines.append(f"> 경고: {warning}")
    if warnings:
        lines.append("")

    if not candidates:
        lines += [
            "## 결과",
            "",
            "후보 요청이 없습니다. `main.py --inspect` 로 수집할 때 **신청 버튼까지 직접 눌러** 주세요.",
            "(`dumps/` 폴더에 요청이 기록되어야 신청 API를 확정할 수 있습니다.)",
        ]
        return "\n".join(lines) + "\n"

    lines += [
        f"## 🔝 유력 후보 Top {min(top, len(candidates))}",
        "",
        "| 순위 | 점수 | 메서드 | URL | 주요 헤더 | 바디 필드 | 응답 | 근거 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for cand in candidates[:top]:
        lines.append(
            "| {rank} | {score} | {method} | {url} | {headers} | {fields} | {status} | {reasons} |".format(
                rank=cand["rank"],
                score=cand["score"],
                method=cand["method"],
                url=f"`{_cell(cand['url'], 90)}`",
                headers=_headers_text(cand.get("headers") or {}),
                fields=_fields_text(cand.get("fields") or {}),
                status=_cell(_status_text(cand), 50),
                reasons=_cell(", ".join(cand.get("reasons") or []) or "-", 50),
            )
        )

    lines += [
        "",
        "## 전체 후보",
        "",
        "| # | 점수 | 메서드 | URL | 바디 필드 | 응답 |",
        "|---|---|---|---|---|---|",
    ]
    for cand in candidates:
        lines.append(
            "| {rank} | {score} | {method} | {url} | {fields} | {status} |".format(
                rank=cand["rank"],
                score=cand["score"],
                method=cand["method"],
                url=f"`{_cell(cand['url'], 110)}`",
                fields=_fields_text(cand.get("fields") or {}, 4),
                status=_cell(_status_text(cand), 40),
            )
        )

    hints = dom_hints(paths)
    if hints:
        lines += ["", "## DOM 힌트 (신청 화면 요소)", ""]
        lines += [f"- {hint}" for hint in hints]

    lines += [
        "",
        "## 다음 단계",
        "",
        "1순위 후보가 신청(POST) 요청이면, 그 URL·헤더·바디를 `config.json` 의 `apply` 항목",
        "(`endpoint_template`, `headers`, `body_template`)에 옮겨 적고 `main.py --apply --event <id> --size <사이즈>` 로 드라이런하세요.",
    ]
    return "\n".join(lines) + "\n"


def report_json(candidates: list[dict], paths: list[Path], warnings: list[str]) -> dict:
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "files": [str(p) for p in paths],
        "warnings": warnings,
        "candidates": [
            {
                "rank": cand["rank"],
                "score": cand["score"],
                "method": cand["method"],
                "url": cand["url"],
                "headers": mask_headers(cand.get("headers") or {}),
                "fields": cand.get("fields") or {},
                "status": cand.get("status"),
                "reasons": cand.get("reasons") or [],
                "source": cand.get("source"),
            }
            for cand in candidates
        ],
    }


def resolve_paths(args: argparse.Namespace) -> list[Path]:
    paths = [Path(p) for p in (args.files or [])]
    if not paths:
        paths = sorted((Path(args.dir) if args.dir else DEFAULT_DUMPS_DIR).glob("inspect_*.json"))
    return [p for p in paths if p.exists()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="dumps/inspect_*.json 분석기")
    parser.add_argument("files", nargs="*", help="덤프 파일 경로 (기본: dumps/inspect_*.json)")
    parser.add_argument("--dir", default=None, help="덤프 폴더 (기본 ./dumps)")
    parser.add_argument("--top", type=int, default=5, help="유력 후보 표시 개수 (기본 5)")
    parser.add_argument("--out", default=None, help="마크다운 저장 경로")
    parser.add_argument("--json", dest="json_out", default=None, help="JSON 요약 저장 경로")
    args = parser.parse_args(argv)

    paths = resolve_paths(args)
    if not paths:
        where = args.dir or DEFAULT_DUMPS_DIR
        print(f"[분석] 덤프 파일이 없습니다: {where}/inspect_*.json", file=sys.stderr)
        return 2

    candidates, warnings = collect_candidates(paths)
    markdown = render_markdown(candidates, paths, warnings, top=args.top)
    print(markdown)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(markdown, encoding="utf-8")
        print(f"[분석] 마크다운 저장: {out_path}")
    if args.json_out:
        json_path = Path(args.json_out)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(report_json(candidates, paths, warnings), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"[분석] JSON 저장: {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
