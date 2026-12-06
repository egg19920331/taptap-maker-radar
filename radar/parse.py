# -*- coding: utf-8 -*-
"""解析层：把 4 类异构数据源统一成标准记录 GameRecord。

支持：
  1. 每日快报的「全量游戏榜单」——网页表格被转成无分隔的连写文本，
     这里用 rank 序列 + 热度单调性做切分还原（见 split_rows / parse_row）。
  2. 榜单页 / 标签页 / 游戏日历的 markdown 文本。
  3. webapiv2 的 JSON（榜单接口）。
  4. 用户自己导入的 CSV / JSON。
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any, Iterable

from .config import BASE, TRACK_RULES, DEFAULT_TRACK

CJK = r"\u4e00-\u9fff"


def tracks_of(tags: Iterable[str]) -> list[str]:
    """把一串原始标签归并到所有命中的赛道。

    一款游戏常常同时属于多个赛道（例如《末日100天》是
    「策略 + 模拟经营 + 生存 + 末日」），单归类会把头部信号全部塞给
    某一个赛道而严重失真，所以这里保留多归属，由分析层展开统计。
    """
    joined = " ".join(tags or [])
    hits = [track for track, keywords in TRACK_RULES
            if any(kw in joined for kw in keywords)]
    return hits or [DEFAULT_TRACK]


def track_of(tags: Iterable[str]) -> str:
    """主赛道（用于展示），取第一个命中的规则。"""
    return tracks_of(tags)[0]


def normalize_tags(raw: str) -> list[str]:
    """标签字符串 → 去重后的标签列表。"""
    if not raw:
        return []
    parts = re.split(r"[,，、·/|]+|\s{2,}", raw.strip())
    out: list[str] = []
    for p in parts:
        p = p.strip().strip("。；;· ")
        if p and p not in out and len(p) <= 20:
            out.append(p)
    return out


def record(**kw: Any) -> dict:
    """构造一条标准记录，补齐默认值。"""
    base = {
        "id": "", "name": "", "author": "", "date": "", "source": "",
        "heat": None, "comments": None, "rating": None, "followers": None,
        "tags": [], "track": DEFAULT_TRACK, "tracks": [], "rank": None, "url": "",
        "name_confidence": "high",
    }
    base.update({k: v for k, v in kw.items() if v is not None or k in ("heat", "comments", "rating", "followers")})
    if not base["tags"]:
        base["tags"] = []
    base["tracks"] = kw.get("tracks") or tracks_of(base["tags"])
    base["track"] = base["tracks"][0]
    return base


# ---------------------------------------------------------------------------
# 1. 每日快报：连写榜单还原
# ---------------------------------------------------------------------------

_TAIL_RE = re.compile(r"(\d+(?:\.\d+)?)([^\d]*)$")


def _rating_candidates(digits: str) -> list[tuple[str, str]]:
    """从 '789139.6' 里枚举 (剩余数字串 S, 评分字符串)。

    '789139.6' → [('78913', '9.6')]  (heat 789 / comments 13 / rating 9.6)
    '367510.0' → [('3675', '10.0')]
    """
    if "." not in digits:
        return []
    intpart, frac = digits.split(".", 1)
    if not frac or not frac.isdigit():
        return []
    out = []
    for width in (1, 2):
        if len(intpart) <= width:
            continue
        x = intpart[-width:]
        value = float(f"{x}.{frac}")
        if 1.0 <= value <= 10.0 and (width == 1 or x.startswith("1")):
            out.append((intpart[:-width], f"{x}.{frac}"))
    return out


def _split_numbers(S: str, prev_heat: float, has_rating: bool) -> list[tuple[float, int, str, float]]:
    """把纯数字串 S 切成 (heat, comments, 残留作者数字, 候选得分)。

    S 可能是 "author_tail + heat + comments"，利用榜单按热度降序的
    单调性与评论数通常很小这两个先验来消歧。
    """
    cands = []
    for m in (1, 2):  # comments 位数
        if len(S) < m + 1:
            continue
        comments = int(S[-m:])
        head = S[:-m]
        for k in (1, 2, 3, 4):  # heat 位数
            if len(head) < k:
                continue
            heat = int(head[-k:])
            tail = head[:-k]
            if heat > prev_heat + 1e-9:      # 违反降序，重罚
                score = -1000.0
            else:
                score = 0.0
                score += min(heat, 300) / 100.0        # 倾向较大的 heat（降序表）
                score -= max(0, comments - 30) / 10.0  # 评论数异常大则降权
                score -= len(tail) * 0.35              # 残留数字越少越好
                if comments == 0:
                    score += 0.15
                if has_rating and comments > 0:
                    score += 0.10                       # 开分作品一般有评论
            cands.append((float(heat), comments, tail, score))
    return cands


def parse_row(seg: str, prev_heat: float) -> dict | None:
    """解析单条连写记录（不含开头的排名数字）。"""
    seg = seg.strip()
    if not seg:
        return None
    m = _TAIL_RE.search(seg)
    if not m:
        return None
    digits, rest = m.group(1), m.group(2)
    prefix = seg[: m.start(1)]

    options: list[tuple[float, int, str, float, str | None, str]] = []
    if rest.lstrip().startswith("—"):
        rating = None
        tags = rest.lstrip()[1:].strip()
        for heat, comments, tail, score in _split_numbers(digits, prev_heat, False):
            options.append((heat, comments, tail, score, rating, tags))
    elif "." in digits:
        tags = rest.strip()
        for S, rstr in _rating_candidates(digits):
            for heat, comments, tail, score in _split_numbers(S, prev_heat, True):
                options.append((heat, comments, tail, score, float(rstr), tags))
    else:
        return None

    if not options:
        return None
    heat, comments, tail, _, rating, tags = max(options, key=lambda o: o[3])
    name_author = prefix + tail
    tags_list = normalize_tags(tags)
    if not tags_list:
        return None

    # 名称与作者连写，无法可靠切分 → 保留整串并标记，报告里只用它做聚合统计
    return {
        "name": name_author,
        "name_confidence": "low",
        "heat": heat,
        "comments": comments,
        "rating": rating,
        "tags": tags_list,
    }


def split_rows(blob: str, n: int, max_heat: float = 5000.0) -> list[tuple[int, str]]:
    """把整段连写榜单按 rank 1..n 切开，返回 [(rank, 记录文本)]。

    用 DFS：每一步期望 rank=i 出现在当前位置，并在后方寻找 rank=i+1
    的候选起点，要求中间片段能被 parse_row 解析成功。
    max_heat 用快报正文里的「头部峰值」做上界，消解首位热度的切分歧义
    （例如 '789139.6' 应切成 789 / 13 / 9.6，而不是 7891 / 3 / 9.6）。
    """
    text = blob.strip()
    candidates: dict[int, list[int]] = {i: [] for i in range(1, n + 2)}
    for i in range(1, n + 1):
        pat = re.compile(r"(?<!\d)" + str(i) + r"(?=[%sA-Za-z《（(])" % CJK)
        candidates[i] = [mm.start() for mm in pat.finditer(text)]
    # 末尾哨兵，代表文本结束
    candidates[n + 1] = [len(text)]

    best: list[tuple[int, str]] = []

    def dfs(i: int, pos: int, prev_heat: float, acc: list) -> None:
        nonlocal best
        if len(acc) > len(best):
            best = list(acc)
        if i > n:
            return
        for nxt in candidates.get(i + 1, []):
            if nxt <= pos:
                continue
            seg = text[pos:nxt]
            # 去掉本条开头的 rank 数字
            head = str(i)
            if not text[pos:pos + len(head)] == head:
                continue
            seg = seg[len(head):]
            parsed = parse_row(seg, prev_heat)
            if parsed is None:
                continue
            heat = parsed["heat"]
            acc.append((i, seg, heat))
            dfs(i + 1, nxt, heat, acc)
            acc.pop()
            if len(best) == n:
                return

    # 起点：rank=1 应当出现在最前面
    for start in candidates[1]:
        if start > 40:
            break
        head = "1"
        if text[start:start + len(head)] != head:
            continue
        dfs(1, start, max_heat, [])
        if len(best) == n:
            break
    return [(r, s) for r, s, _ in best]


def parse_daily_report(text: str, date: str = "", url: str = "") -> list[dict]:
    """解析一篇「TapTap 制造每日快报」中的全量游戏榜单。"""
    m = re.search(r"八、全量游戏榜单.*?\n(.*?)(?:\n>|$)", text, re.S)
    blob = m.group(1).strip() if m else ""
    if not blob:
        # 兼容粘贴时丢了标题的情况：取「全量游戏榜单」到脚注之间的正文
        m2 = re.search(r"全量游戏榜单[^\n]*\n(.*?)(?:评分「—」表示|$)", text, re.S)
        blob = m2.group(1).strip() if m2 else ""
    if not blob:
        # 最后兜底：直接取包含「排名游戏名字」的那一整行
        for line in text.splitlines():
            if "排名游戏名字" in line and len(line) > 200:
                blob = line.strip()
                break
    if not blob:
        blob = text
    # 统计总条数
    count_m = re.search(r"今日该频道首发\s*(\d+)\s*款", text)
    n = int(count_m.group(1)) if count_m else 60
    peak_m = re.search(r"峰值\s*(\d+)", text)
    max_heat = float(peak_m.group(1)) if peak_m else 5000.0
    rows = split_rows(blob, n, max_heat)
    out = []
    prev = max_heat
    for rank, seg in rows:
        p = parse_row(seg, prev)
        if p is None:
            continue
        prev = p["heat"]
        out.append(record(
            id=f"daily-{date}-{rank}", name=p["name"], date=date,
            source="daily_report", heat=p["heat"], comments=p["comments"],
            rating=p["rating"], tags=p["tags"], rank=rank, url=url,
            name_confidence=p["name_confidence"],
        ))
    return out


# ---------------------------------------------------------------------------
# 2. 榜单页 / 标签页 / 日历页 markdown
# ---------------------------------------------------------------------------

_LINK_RE = re.compile(r"https?://www\.taptap\.cn/app/(\d+)[^\s\)]*")
_SCORE_RE = re.compile(r"(?<![\d.])(\d{1,2}\.\d|10)(?![\d.])")


def parse_app_links(text: str, source: str, date: str = "", chart: str = "",
                    date_resolver=None) -> list[dict]:
    """通用：从含 /app/{id} 链接的 markdown 中抽取游戏条目。

    榜单页/日历页/标签页的 markdown 形态类似：
      [名称 \ 事件 \ 8.5 \ 标签·标签](https://www.taptap.cn/app/1040427?os=android)
    """
    out, seen = [], set()
    for mm in re.finditer(r"\[([^\]]{2,160}?)\]\((https?://www\.taptap\.cn/app/\d+[^\)]*)\)", text, re.S):
        body, url = mm.group(1), mm.group(2)
        app_id = re.search(r"/app/(\d+)", url)
        if not app_id:
            continue
        aid = app_id.group(1)
        lines = [re.sub(r"\\\s*", " ", x).strip() for x in body.split("\n") if x.strip()]
        lines = [x for x in lines if x and x != "查看"]
        if not lines:
            continue
        name = lines[0]
        # 评分：找形如 8.5 / 10 / 9.6 的独立数字
        rating = None
        for ln in lines[1:]:
            sm = _SCORE_RE.search(ln)
            if sm and len(ln) <= 8:
                rating = float(sm.group(1))
                break
        # 标签：优先取含「·」的标签行，排除事件/榜单/占位等噪声行
        noise = r"(榜|测试|首发|预约|更新|折扣|开始|今日|昨天|明天|收起|查看|限量|不限量|推荐|评分|试玩|下载|购买|关注|热度|厂商|日期|年龄|上线|移动|电脑|高分游戏|新版本|#)"
        tags: list[str] = []
        for ln in lines[1:]:
            if re.search(noise, ln):
                continue
            if "·" in ln or re.search(r"[%s]{2,}" % CJK, ln):
                tags = normalize_tags(ln.replace("·", ","))
                if tags:
                    break
        key = (aid, name)
        if key in seen:
            continue
        seen.add(key)
        resolved_date = date_resolver(mm.start()) if date_resolver else date
        out.append(record(
            id=aid, name=name, date=resolved_date, source=source, rating=rating,
            tags=tags, url=url.split("?")[0], chart=chart,
        ))
    return out


def parse_calendar(text: str, date: str = "", year: int = 2026) -> list[dict]:
    """日历页按「## 11月20」这类小标题给每条记录还原真实日期。"""
    heads = [(mm.start(), f"{year}-{int(mm.group(1)):02d}-{int(mm.group(2)):02d}")
             for mm in re.finditer(r"^##\s*(\d{1,2})月(\d{1,2})", text, re.M)]

    def resolver(pos: int) -> str:
        hit = date
        for start, d in heads:
            if start <= pos:
                hit = d
            else:
                break
        return hit

    recs = parse_app_links(text, "calendar", date, date_resolver=resolver)
    # 日历页中只有带 TapTap制造 标签的才是目标样本，其余保留用于计算供给基数
    return recs


def parse_tag_page(text: str, date: str = "") -> list[dict]:
    return parse_app_links(text, "tag", date, chart="TapTap制造标签页")


def parse_chart_page(text: str, date: str = "") -> list[dict]:
    """榜单页 markdown：按小标题切分不同榜单，记录榜单归属与名次。"""
    recs = parse_app_links(text, "chart", date)
    sections = re.split(r"\n(?=(?:热门榜|预约榜|热玩榜|新品榜|聚光灯榜|热卖榜|新版本榜|独家榜|[\u4e00-\u9fff]{2,8}榜)\s*\n)", text)
    # 简单策略：按条目出现顺序给同榜内名次（同一个榜一般 10 条）
    for i, r in enumerate(recs):
        r["rank"] = (i % 10) + 1
        r["chart"] = "top/download"
    return recs


# ---------------------------------------------------------------------------
# 3. webapiv2 JSON
# ---------------------------------------------------------------------------

def parse_webapi_charts(obj: Any, date: str = "", chart: str = "hot") -> list[dict]:
    """解析 /webapiv2/app-top/v2/hits 返回体。

    该接口返回精简结构 data.list[].app.{id,tags[],highlight_tags[]}，
    名称/评分需用 /app/{id} 详情页补全（见 fetch.enrich_records）。
    """
    try:
        lst = obj["data"]["list"]
    except (KeyError, TypeError):
        return []
    out = []
    for i, item in enumerate(lst, 1):
        app = item.get("app") or {}
        aid = str(app.get("id") or "")
        if not aid:
            continue
        labels = [t.get("data", {}).get("label") for t in app.get("highlight_tags", [])]
        labels = [x for x in labels if x]
        out.append(record(
            id=aid, date=date, source="webapi", rank=i, chart=chart,
            tags=labels, url=f"{BASE}/app/{aid}", name=f"app-{aid}",
            name_confidence="low",
        ))
    return out


def parse_app_detail_html(text: str, app_id: str) -> dict:
    """从 /app/{id} 页面文本里补出评分、热度/关注、标签、名称。"""
    def grab(pattern: str) -> str:
        mm = re.search(pattern, text, re.S)
        return mm.group(1).strip() if mm else ""

    def cn_num(s: str) -> float | None:
        if not s:
            return None
        mm = re.search(r"([\d.]+)\s*(万|亿)?", s)
        if not mm:
            return None
        v = float(mm.group(1))
        return v * (10000 if mm.group(2) == "万" else 1e8 if mm.group(2) == "亿" else 1)

    name = grab(r"#\s*([^\n#]{2,60})")
    followers = cn_num(grab(r"关注\s*([\d.]+\s*万?)"))
    heat = cn_num(grab(r"热度\s*\n?\s*([\d.]+\s*万?)"))
    tags = re.findall(r'/tag/([^\)"\s]+)', text)
    import urllib.parse
    tags = [urllib.parse.unquote(t) for t in tags]
    sm = re.search(r"(?<![\d.])(\d{1,2}\.\d|10)(?![\d.])", text[:1200])
    return {
        "id": app_id, "name": name, "followers": followers, "heat": heat,
        "rating": float(sm.group(1)) if sm else None, "tags": tags,
    }


# ---------------------------------------------------------------------------
# 4. 导入 / 快照 IO
# ---------------------------------------------------------------------------

def parse_csv(path: str | Path) -> list[dict]:
    """导入用户自己的 CSV。必需列：name；可选：tags,rating,heat,comments,date,source,rank"""
    out = []
    with open(path, "r", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            tags = normalize_tags(row.get("tags", ""))
            def num(key: str):
                v = (row.get(key) or "").strip()
                try:
                    return float(v) if v else None
                except ValueError:
                    return None
            out.append(record(
                id=row.get("id", ""), name=row.get("name", ""), author=row.get("author", ""),
                date=row.get("date", ""), source=row.get("source", "import"),
                rating=num("rating"), heat=num("heat"), comments=num("comments"),
                followers=num("followers"), tags=tags,
                rank=int(float(row["rank"])) if (row.get("rank") or "").strip().isdigit() else None,
                url=row.get("url", ""),
            ))
    return out


def load_raw_dir(raw_dir: str | Path) -> tuple[list[dict], list[dict]]:
    """遍历 data/raw，按文件名前缀分派解析器。

    返回 (标准记录列表, 元信息列表)。
    """
    raw_dir = Path(raw_dir)
    records: list[dict] = []
    meta: list[dict] = []
    for p in sorted(raw_dir.glob("*.txt")):
        text = p.read_text(encoding="utf-8")
        stem = p.stem
        date_m = re.search(r"(\d{4}-\d{2}-\d{2})", stem)
        date = date_m.group(1) if date_m else ""
        url_m = re.search(r"^(?:#|//)\s*url:\s*(\S+)", text, re.M)
        url = url_m.group(1) if url_m else ""
        if stem.startswith("daily_"):
            got = parse_daily_report(text, date, url)
        elif stem.startswith("calendar_"):
            ym = re.search(r"(\d{4})", stem)
            got = parse_calendar(text, date, year=int(ym.group(1)) if ym else 2026)
        elif stem.startswith("tag_"):
            got = parse_tag_page(text, date)
        elif stem.startswith("charts_"):
            got = parse_chart_page(text, date)
        else:
            continue
        records.extend(got)
        meta.append({"file": p.name, "date": date, "url": url, "count": len(got)})
        # 补充来源 URL
        for r in got:
            if url and not r.get("url"):
                r["url"] = url
    return records, meta


def save_snapshot(records: list[dict], meta: list[dict], highlights: list[dict], path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(
        json.dumps({"meta": meta, "highlights": highlights, "records": records},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_snapshot(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
