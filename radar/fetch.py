# -*- coding: utf-8 -*-
"""采集层：TapTap 公开数据接入。

三条通路：
  A. 站内 Web API v2（浏览器端公开 JSON 接口）——榜单 app id / 标签 / 高亮标签
  B. 公开页面（榜单页 / TapTap制造标签页 / 游戏日历 / 应用详情 / 社区每日快报）
  C. 官方 TDS 开放 API（需自有应用凭证，仅用于读取自己的运营数据，非必需）

设计要点：低频、带磁盘缓存、失败自动降级，不绕过登录与鉴权。
"""

from __future__ import annotations

import time
import urllib.parse
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from . import config as C
from . import parse as P

try:
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
except ImportError:  # pragma: no cover
    HTTPAdapter = None
    Retry = None


class TapTapClient:
    """带礼貌限流、磁盘缓存与重试的 HTTP 客户端。"""

    def __init__(self, cache_dir: str | Path | None = None, interval: float = C.REQUEST_INTERVAL,
                 timeout: int = C.REQUEST_TIMEOUT, proxy: str | None = None,
                 cookie: str | None = None, verbose: bool = True):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.interval = interval
        self.timeout = timeout
        self.verbose = verbose
        self._last = 0.0
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": C.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": C.BASE + "/",
        })
        if cookie:
            self.session.headers.update({"Cookie": cookie})
        if proxy:
            self.session.proxies.update({"http": proxy, "https": proxy})
        if HTTPAdapter and Retry:
            retry = Retry(total=2, backoff_factor=0.8, status_forcelist=[429, 500, 502, 503, 504])
            self.session.mount("https://", HTTPAdapter(max_retries=retry))
            self.session.mount("http://", HTTPAdapter(max_retries=retry))

    def _cache_path(self, url: str) -> Path | None:
        if not self.cache_dir:
            return None
        import hashlib
        return self.cache_dir / (hashlib.md5(url.encode()).hexdigest() + ".txt")

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"  [fetch] {msg}")

    def get(self, url: str, params: dict | None = None, use_cache: bool = True) -> str | None:
        full = url + ("?" + urllib.parse.urlencode(params) if params else "")
        cp = self._cache_path(full)
        if use_cache and cp and cp.exists() and time.time() - cp.stat().st_mtime < C.CACHE_TTL:
            self._log(f"缓存命中 {full[:90]}")
            return cp.read_text(encoding="utf-8")
        wait = self.interval - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout)
            self._last = time.time()
            if resp.status_code != 200:
                self._log(f"HTTP {resp.status_code} {full[:90]}")
                return None
            resp.encoding = resp.apparent_encoding or "utf-8"
            body = resp.text
            if cp:
                cp.write_text(body, encoding="utf-8")
            return body
        except Exception as exc:  # noqa: BLE001
            self._log(f"请求失败 {type(exc).__name__}: {exc}")
            return None

    def get_json(self, url: str, params: dict | None = None) -> Any | None:
        raw = self.get(url, params)
        if not raw:
            return None
        try:
            import json
            return json.loads(raw)
        except Exception:
            return None


def html_to_text(html: str) -> str:
    """把页面 HTML 转成 parse 层能吃的文本：正文 + 所有 /app/ 链接的 markdown 形式。"""
    soup = BeautifulSoup(html, "html.parser")
    body = soup.get_text("\n", strip=True)
    links = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/app/" not in href:
            continue
        if href.startswith("/"):
            href = C.BASE + href
        if "/app/" in href:
            txt = a.get_text("\n", strip=True).replace("[", "(").replace("]", ")")
            key = (href.split("?")[0], txt[:40])
            if key in seen or not txt:
                continue
            seen.add(key)
            links.append(f"[{txt}]({href})")
    return body + "\n\n" + "\n".join(links)


# ---------------------------------------------------------------------------
# A. 站内 Web API v2
# ---------------------------------------------------------------------------

def fetch_charts_api(client: TapTapClient, type_name: str = "hot",
                     date_str: str = "") -> list[dict]:
    """榜单接口。type_name 常见取值：hot / new / reserve / played / sell 等。"""
    params = {
        "platform": "android", "type_name": type_name, "dataSource": "Android",
        "X-UA": C.XUA,
    }
    obj = client.get_json(C.API_CHARTS, params)
    if not obj:
        return []
    if isinstance(obj, dict) and obj.get("success") is False:
        client._log(f"接口返回错误：{obj.get('data', {}).get('msg', '')}")
        return []
    return P.parse_webapi_charts(obj, date_str, chart=f"webapi:{type_name}")


def enrich_records(client: TapTapClient, recs: list[dict], limit: int = 30) -> list[dict]:
    """给 webapi 拿到的 app id 补全名称 / 评分 / 关注 / 标签。"""
    for r in recs[:limit]:
        if not r.get("id"):
            continue
        html = client.get(C.APP_DETAIL.format(id=r["id"]))
        if not html:
            continue
        detail = P.parse_app_detail_html(html_to_text(html), r["id"])
        if detail.get("name"):
            r["name"] = detail["name"]
            r["name_confidence"] = "high"
        for key in ("rating", "followers", "heat"):
            if detail.get(key) is not None:
                r[key] = detail[key]
        if detail.get("tags"):
            r["tags"] = list(dict.fromkeys(r["tags"] + detail["tags"]))
            r["tracks"] = P.tracks_of(r["tags"])
            r["track"] = r["tracks"][0]
    return recs


# ---------------------------------------------------------------------------
# B. 公开页面
# ---------------------------------------------------------------------------

def fetch_page_records(client: TapTapClient, url: str, source: str,
                       date_str: str = "", chart: str = "") -> list[dict]:
    html = client.get(url)
    if not html:
        return []
    text = html_to_text(html)
    if source == "calendar":
        recs = P.parse_calendar(text, date_str)
    elif source == "tag":
        recs = P.parse_tag_page(text, date_str)
    else:
        recs = P.parse_chart_page(text, date_str)
    if chart:
        for r in recs:
            r["chart"] = chart
    return recs


def fetch_daily_report(client: TapTapClient, moment_id: str, date_str: str) -> list[dict]:
    url = C.DAILY_REPORT.format(id=moment_id)
    html = client.get(url)
    if not html:
        return []
    text = html_to_text(html)
    return P.parse_daily_report(text, date_str, url)


def fetch_calendar_range(client: TapTapClient, days: int, end: date | None = None) -> list[dict]:
    end = end or date.today()
    out = []
    for i in range(days):
        d = (end - timedelta(days=i)).isoformat()
        recs = fetch_page_records(client, C.CALENDAR.format(date=d), "calendar", d)
        client._log(f"日历 {d}: {len(recs)} 条")
        out.extend(recs)
    return out


# ---------------------------------------------------------------------------
# C. 官方 TDS 开放 API（可选）
# ---------------------------------------------------------------------------

def fetch_tds_self_data(client_id: str, client_secret: str, endpoint: str) -> Any | None:
    """占位实现：官方开放平台用于读取自有应用数据。

    TapTap 开放平台的接口按应用授权，凭证与路径以 developer.taptap.cn 文档为准；
    这里只提供统一的调用位置，避免把市场分析数据和私有运营数据混在一起。
    """
    if not (client_id and client_secret and endpoint):
        return None
    try:
        resp = requests.post(
            endpoint,
            json={"client_id": client_id, "client_secret": client_secret},
            timeout=C.REQUEST_TIMEOUT,
        )
        return resp.json() if resp.ok else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 组合入口
# ---------------------------------------------------------------------------

def fetch_all(days: int = 7, cache_dir: str | Path | None = None,
              proxy: str | None = None, cookie: str | None = None,
              enrich_limit: int = 20, verbose: bool = True) -> tuple[list[dict], list[dict]]:
    """抓取全量样本。返回 (记录, 元信息)。任何一路失败都不影响其它路。"""
    client = TapTapClient(cache_dir=cache_dir, proxy=proxy, cookie=cookie, verbose=verbose)
    records: list[dict] = []
    meta: list[dict] = []

    def add(name: str, recs: list[dict], url: str = "") -> None:
        records.extend(recs)
        meta.append({"file": name, "date": date.today().isoformat(), "url": url, "count": len(recs)})
        if verbose:
            print(f"  · {name}: {len(recs)} 条")

    if verbose:
        print("采集 A · 站内榜单 API")
    for tn in ("hot", "new"):
        recs = fetch_charts_api(client, tn, date.today().isoformat())
        if recs and enrich_limit:
            recs = enrich_records(client, recs, limit=enrich_limit)
        add(f"webapi_{tn}", recs, C.API_CHARTS)

    if verbose:
        print("采集 B · 公开页面")
    add("charts_top", fetch_page_records(client, C.CHART_PAGE, "chart", chart="top/download"))
    add("charts_new", fetch_page_records(client, C.CHART_NEW, "chart", chart="top/download/new"))
    add("tag_maker", fetch_page_records(client, C.TAG_MAKER, "tag", chart="TapTap制造标签页"))
    add("calendar", fetch_calendar_range(client, days), C.CALENDAR.format(date="{date}"))

    if verbose:
        print("采集 C · 制造频道每日快报")
    for d, mid in C.KNOWN_REPORTS:
        add(f"daily_{d}", fetch_daily_report(client, mid, d), C.DAILY_REPORT.format(id=mid))

    return records, meta
