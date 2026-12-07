# -*- coding: utf-8 -*-
"""典型案例与数据溯源。

两个职责：

1. **讲清数据来自哪个网页**。归档里大量记录的 url 是 ``/app/{id}`` 作品详情页，
   那是「单条作品的链接」，不是采集来源页；真正的来源页要按 ``source`` + ``chart``
   反查（每日快报 / 游戏日历 / 榜单页 / 标签页），这里统一还原成可读、可点开的名称。

2. **给机会与避坑配上具体作品案例**。归因只使用公开可观测指标（热度、排名、
   评分、评论数、标签、赛道供给与头部命中效率），并且明确写成推断，不冒充
   平台官方结论；连写榜单无法可靠还原的名称一律匿名标注，避免误认作品。
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from pathlib import Path

from .config import (APP_DETAIL, AVOID_LIST, BASE, CALENDAR, CHART_PAGE,
                     TAG_MAKER, TRACK_RULES)

VERIFIED_FILE = Path(__file__).resolve().parents[1] / "data" / "verified_games.json"

METHOD_NOTE = (
    "具体作品的数据逐页取自 TapTap 作品详情页（/app/{id}），只记录页面实际显示的字段："
    "作品页未展示评分时一律留空，不沿用榜单页或快报里的评分；热度 / 关注保留页面原样文本。"
    "归因是基于这些公开指标的推断，不是平台官方结论。每日快报的连写榜单只用于统计，"
    "不再当作具体作品案例——名称与作者无法可靠切分时，宁可不点名。"
)

VERIFIED_NOTE = (
    "下列案例均来自已核实的 TapTap 作品详情页，名称、标签与热度 / 关注可在作品页直接核对；"
    "指标口径以页面显示为准，与快报 / 榜单口径不完全可比。"
)

DETAIL_NOTE = (
    "作品详情页 /app/{id} 是单条作品的落地页，不是采集来源；"
    "上面的网页才是这份数据实际读取的地方。"
)

_SRC_ORDER = {"daily_report": 0, "calendar": 1, "chart": 2, "tag": 3, "webapi": 4}


# ---------------------------------------------------------------------------
# 一、来源网页
# ---------------------------------------------------------------------------

def _calendar_url(date_str: str) -> str:
    return CALENDAR.format(date=date_str) if date_str else CALENDAR.format(date="2026-12-05")


def build_source_pages(records: list[dict]) -> dict:
    """把本期记录反查成「来自哪些网页」的结构化清单。"""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        groups[r.get("source") or "unknown"].append(r)

    out: list[dict] = []
    for src in sorted(groups, key=lambda s: _SRC_ORDER.get(s, 9)):
        rs = groups[src]

        if src == "daily_report":
            by_url: dict[str, list[dict]] = defaultdict(list)
            for r in rs:
                by_url[r.get("url") or ""].append(r)
            for url, items in sorted(by_url.items()):
                ds = sorted({x.get("date") for x in items if x.get("date")})
                label = ("TapTap 制造 · 每日快报（" + "、".join(ds) + "）") if ds \
                    else "TapTap 制造 · 每日快报"
                out.append({
                    "label": label, "url": url, "kind": "官方社区快报", "tone": "green",
                    "records": len(items), "pages": 1,
                    "note": "官方社区发布的当日全量新品榜单，含排名、热度、评论数、评分与标签；"
                            "是本站热度类指标的唯一来源。",
                    "extra_urls": [],
                })

        elif src == "calendar":
            ds = sorted({x.get("date") for x in rs if x.get("date")})
            out.append({
                "label": "TapTap 游戏日历（按上架日）",
                "url": _calendar_url(ds[-1] if ds else ""),
                "kind": "站内页面", "tone": "blue",
                "records": len(rs), "pages": max(len(ds), 1),
                "note": "按上架日期列出的新品。轻量快照：只有上架信息、评分与标签，"
                        "没有热度和评论，因此不参与流量类指标与机会分。",
                "extra_urls": [_calendar_url(d) for d in ds],
            })

        elif src == "chart":
            charts = sorted({str(x.get("chart")) for x in rs if x.get("chart")})
            out.append({
                "label": "TapTap 安卓榜单页 · /top/download",
                "url": CHART_PAGE, "kind": "站内榜单", "tone": "blue",
                "records": len(rs), "pages": 1,
                "note": "榜单页快照，含名次、评分与标签；来源标记：" +
                        ("、".join(charts) if charts else "top/download") +
                        "。用于观察头部题材，不并入每日快报的热度口径。",
                "extra_urls": [],
            })

        elif src == "tag":
            out.append({
                "label": "「TapTap制造」标签页",
                "url": TAG_MAKER, "kind": "站内标签页", "tone": "blue",
                "records": len(rs), "pages": 1,
                "note": "平台按「TapTap制造」标签聚合的作品列表，用于补充题材与评分样本；"
                        "无热度口径。",
                "extra_urls": [],
            })

        else:
            out.append({
                "label": f"其它来源（{src}）", "url": "",
                "kind": "其它", "tone": "gray", "records": len(rs), "pages": 0,
                "note": "来源类型未在站内映射表中登记，请按记录里的 url 核对。",
                "extra_urls": [],
            })

    detail_count = sum(1 for r in records if "/app/" in (r.get("url") or ""))
    return {
        "pages": out,
        "detail_count": detail_count,
        "detail_note": DETAIL_NOTE,
        "method": "来源网页按记录的 source / chart 字段反查；同一网页的多条记录合并展示。",
    }


def site_source_catalog() -> list[dict]:
    """全站数据来源清单，用于关于页。"""
    return [
        {"label": "TapTap 制造 · 每日快报", "url": BASE + "/moment/838207371497963955",
         "kind": "官方社区快报", "note": "当日全量新品榜单，含排名 / 热度 / 评论 / 评分 / 标签。热度类指标只认这一份。"},
        {"label": "TapTap 游戏日历", "url": _calendar_url("2026-12-05"),
         "kind": "站内页面", "note": "按上架日期列新品，只有上架信息、评分与标签，属轻量快照。"},
        {"label": "TapTap 安卓下载榜 / 新品榜", "url": CHART_PAGE,
         "kind": "站内榜单", "note": "榜单页快照，用于观察头部题材与评分，不并入快报热度口径。"},
        {"label": "「TapTap制造」标签页", "url": TAG_MAKER,
         "kind": "站内标签页", "note": "按制造标签聚合的作品列表，补充题材与评分样本。"},
        {"label": "站内公开接口 app-top/v2/hits", "url": BASE + "/webapiv2/app-top/v2/hits",
         "kind": "浏览器端公开接口", "note": "浏览器端公开 JSON 接口，用于校验榜单条目；依赖 X-UA 参数，结构可能随版本调整。"},
        {"label": "作品详情页 /app/{id}", "url": APP_DETAIL.format(id="1040427"),
         "kind": "单条作品落地页", "note": "单条作品的详情页链接，不是采集来源页。"},
        {"label": "TapTap 开放平台（官方文档）", "url": "https://developer.taptap.cn/",
         "kind": "官方文档", "note": "提供登录、排行榜、云存档等游戏内 SDK 能力，不提供全站榜单 / 品类分析 API。"},
    ]


# ---------------------------------------------------------------------------
# 二、典型案例
# ---------------------------------------------------------------------------

def _display_name(r: dict, highlights: list[dict]) -> tuple[str, bool, str]:
    """优先用人工核对清单里的展示名；还原不了就匿名，绝不展示错名。"""
    raw = (r.get("name") or "").strip()
    for h in highlights:
        if h.get("date") != r.get("date"):
            continue
        hh, rh = h.get("heat"), r.get("heat")
        if isinstance(hh, (int, float)) and rh is not None and abs(float(hh) - float(rh)) < 0.5:
            return h["name"], True, h.get("note", "")
        if (h.get("rating") is not None and r.get("rating") is not None
                and abs(float(h["rating"]) - float(r["rating"])) < 0.05 and (rh or 0) > 100):
            return h["name"], True, h.get("note", "")
    for h in highlights:
        n = h.get("name") or ""
        if n and raw.startswith(n) and h.get("date") == r.get("date"):
            return n, True, h.get("note", "")
    if r.get("name_confidence") == "high" and raw:
        return raw, True, ""
    rank = r.get("rank")
    label = f"第 {rank} 名" if rank else "某款作品"
    return f"{label}（名称未可靠还原）", False, ""


def _track_of(r: dict, track_map: dict) -> dict | None:
    for t in (r.get("tracks") or [r.get("track")]):
        if t in track_map:
            return track_map[t]
    return None


def _avoid_label(track: str) -> str:
    if not track:
        return "在拥挤赛道做泛品类堆量"
    if "角色扮演" in track or "修仙" in track:
        return next((a["title"] for a in AVOID_LIST if "修仙" in a["title"]), "纯换皮修仙 / 国风 RPG")
    if "知识" in track or "益智" in track:
        return next((a["title"] for a in AVOID_LIST if "知识问答" in a["title"]), "无玩法壳的纯知识问答堆量")
    return "在拥挤赛道做泛品类堆量（供给多 ≠ 回报高）"


def _picker(recs: list[dict], median: float | None, peak: float | None,
            limit: int, highlights: list[dict] | None = None
            ) -> tuple[list[tuple[dict, str]], list[tuple[dict, str]]]:
    """从一池记录里挑成功 / 失败样本，返回 (good, bad) 的 (record, kind) 列表。

    「跑出来了」必须是头部作品：排名 10 开外但热度略高于中位的（例如高分低曝的
    《太虚图局》），应归到失败侧的「分发没打开」，不能算成功案例。
    """
    med = median or 0.0
    ranked = [r for r in recs if r.get("rank")]
    hl = highlights or []

    def good_ok(r: dict) -> bool:
        if (r.get("rank") or 999) > 10:
            return False
        rating, heat = r.get("rating"), r.get("heat") or 0
        if rating is not None and float(rating) < 7.5:
            return False
        if rating is not None and float(rating) >= 8.0 and heat >= med * 0.8:
            return True
        if med and heat >= med * 3:
            return True
        return False

    def gkey(r: dict):
        _, exact, _ = _display_name(r, hl)
        return (0 if exact else 1, -(r.get("rating") or 0), r.get("rank") or 999)

    good = sorted([r for r in ranked if good_ok(r)], key=gkey)[:limit]
    good_ids = {r.get("id") for r in good}

    bad: list[tuple[dict, str]] = []
    seen: set = set(good_ids)

    def add(r: dict, kind: str) -> None:
        if r.get("id") not in seen:
            seen.add(r.get("id"))
            bad.append((r, kind))

    # 1) 拿到曝光却没接住口碑：最典型的「热度不等于成功」
    for r in ranked:
        rating, heat = r.get("rating"), r.get("heat") or 0
        if rating is not None and float(rating) < 7.5 and med and heat >= med * 2:
            add(r, "hot_but_bad")
    # 2) 质量在线但分发没打开
    ceiling = (peak or med * 3) * 0.25
    for r in ranked:
        rating, heat = r.get("rating"), r.get("heat")
        if rating is not None and float(rating) >= 8.5 and heat is not None and heat < ceiling:
            add(r, "buried")
    # 3) 零评论、未开分的「纯占位」：连被点开评价的机会都没拿到
    ph = [r for r in ranked
          if (r.get("comments") or 0) == 0 and r.get("rating") is None
          and (r.get("heat") or 0) <= max(med, 1)]
    ph.sort(key=lambda r: -(r.get("rank") or 0))
    for r in ph[:2]:
        add(r, "placeholder")

    return [(r, "exposure") for r in good], bad[:limit]


def _case_item(r: dict, kind: str, side: str, ctx: dict) -> dict:
    med = ctx.get("median") or 0.0
    peak = ctx.get("peak")
    zero_rate = ctx.get("zero_rate")
    track_map = ctx.get("track_map") or {}
    highlights = ctx.get("highlights") or []
    fallback = bool(ctx.get("fallback"))
    # 跨期案例必须按案例自身所在日期的口径描述，不能拿本期中位去套别期数据
    dayword = f"{r.get('date')} 当日" if fallback else "当日"
    periodword = "该期" if fallback else "本期"

    name, exact, note = _display_name(r, highlights)
    heat, rating = r.get("heat"), r.get("rating")
    comments, rank = r.get("comments"), r.get("rank")
    tracks = r.get("tracks") or [r.get("track")]
    track = next((t for t in tracks if t in track_map), tracks[0] if tracks else "")
    tinfo = _track_of(r, track_map)
    tags = r.get("tags") or []

    reasons: list[str] = []
    if side == "good":
        if heat is not None and med:
            reasons.append(
                f"热度 {heat:.0f}，是{' ' if fallback else ''}{dayword}中位 {med:.0f} 的 {heat / med:.1f}×"
                + (f"，排在第 {rank} 名" if rank else "")
                + "——曝光侧确实跑通了，不是靠运气混进榜单。")
        if rating is not None:
            c = f"、{comments:.0f} 条评论" if comments else ""
            reasons.append(f"评分 {rating:.1f}{c}，说明不只是被点开，还留下了口碑与互动，"
                           "在普遍零互动的新品里属于少数接住玩家的样本。")
        elif comments:
            reasons.append(f"拿到 {comments:.0f} 条评论，{dayword}多数新品是零评论，"
                           "这一款至少让玩家愿意停下来反馈。")
        if len(tracks) >= 2:
            reasons.append(f"标签同时落到 {'、'.join(tracks[:4])} {len(tracks)} 个赛道，"
                           "可发现入口比单标签作品多，题材叠加放大了被搜到的概率。")
        if tinfo:
            hit = float(tinfo.get("hit_efficiency") or 0)
            reasons.append(
                f"所属「{tinfo['track']}」{periodword}供给 {tinfo['supply']} 款、头部命中效率 {hit:.2f}×——"
                + ("用更少供给抢到更多曝光，赛道本身处在有效窗口。" if hit >= 1
                   else "赛道整体偏拥挤，这一款是靠具体切口而不是靠堆量跑出来的。"))
        if note:
            reasons.append(f"人工核对备注：{note}")
        verdict = ("又热又好：曝光与口碑同时在线" if rating and rating >= 8.0 and heat and med and heat >= med
                   else "曝光跑通：先拿到了被看见的机会")
        lesson = ("可借鉴：选一个能一句话讲清的具体场景做标题，玩法收敛到规则 / 数值 / 文本驱动；"
                  "先用 2~4 天小原型验证标题钩子，再决定要不要扩内容。")
        if tinfo:
            hit = float(tinfo.get("hit_efficiency") or 0)
            link = (f"对应机会：{tinfo['track']} · 机会分 {float(tinfo.get('score') or 0):.0f}"
                    f" · 命中 {hit:.2f}×（赛道处在有效窗口）" if hit >= 1 else
                    f"对应机会：{tinfo['track']} 的个体突破 · 赛道命中仅 {hit:.2f}×，"
                    "靠的是具体切口而不是赛道红利")
        else:
            link = "对应机会：本期头部曝光窗口"
    else:
        if kind == "hot_but_bad":
            reasons.append(
                f"热度 {heat:.0f}、第 {rank} 名，评分却只有 {rating:.1f}"
                + (f"，还有 {comments:.0f} 条评论" if comments else "")
                + "——曝光买到了，内容没接住，属于典型的「热度 ≠ 口碑」。")
            if peak and heat:
                reasons.append(f"它是{dayword}峰值 {peak:.0f} 附近的作品，说明平台给了流量；"
                               "低分更可能出在玩法完成度与预期管理，而不是没人看见。")
            verdict = "拿到曝光却没接住口碑"
            lesson = "应避免：别把「有热度」当成功。先把核心玩法闭环做扎实再冲曝光，低开分会反过来压制后续分发。"
        elif kind == "buried":
            reasons.append(
                f"评分 {rating:.1f} 并不低，热度却只有 {heat:.0f}"
                + (f"（{dayword}中位 {med:.0f}）" if med else "")
                + "，差距更可能出在标题 / 题材钩子与首屏信息，而不是玩法质量。")
            if len(tags) <= 1:
                reasons.append(f"只挂了 {len(tags) or 0} 个标签，可发现入口窄，"
                               "在按标签分发的列表里天然吃亏。")
            verdict = "质量在线，分发没打开"
            lesson = "应避免：好玩法不等于好标题。上线前先把「一句话说清具体场景」的钩子和标签覆盖补齐。"
        else:
            reasons.append(
                "0 条评论、未开分，属于快报里的「纯占位」——连被点开并评价的机会都没拿到；"
                + (f"{dayword}约 {zero_rate * 100:.0f}% 的新品是同样状态。" if zero_rate is not None
                   else "这不是个别现象，而是制造频道冷启动的常态。"))
            if heat is not None and med:
                if heat <= 0:
                    reasons.append("热度为 0，没有进入任何有效分发。")
                else:
                    reasons.append(f"热度 {heat:.0f}，仅为{dayword}中位 {med:.0f} 的 "
                                   f"{heat / med * 100:.0f}%。")
            elif heat is not None:
                reasons.append(f"热度 {heat:.0f}，处于榜单尾部。")
            hit = float((tinfo or {}).get("hit_efficiency") or 0)
            if tinfo:
                share = float(tinfo.get("share") or 0)
                if hit >= 1.0:
                    reasons.append(
                        f"所属「{tinfo['track']}」{periodword}供给 {tinfo['supply']} 款、"
                        f"头部命中效率 {hit:.2f}×，赛道本身处在有效窗口；"
                        "同一赛道里既有跑出来的头部也有零互动尾部，说明蹭对赛道并不够，"
                        "缺的是具体切口与标题钩子。")
                else:
                    reasons.append(
                        f"所属「{tinfo['track']}」{periodword}供给 {tinfo['supply']} 款（占比 {share:.0%}），"
                        f"头部命中效率只有 {hit:.2f}×——供给被摊薄，堆量换不来曝光。")
            verdict = "连被点开评价的机会都没拿到"
            # 赛道处在有效窗口时，问题不在「堆量拥挤」，而在缺具体切口；结论与建议必须同口径
            if hit >= 1.0:
                lesson = ("应避免：蹭对赛道也不等于能拿到曝光。先锁定一个具体切口，"
                          "把标题钩子与标签覆盖补齐，再决定要不要开工。")
            else:
                lesson = "应避免：别在拥挤赛道做泛品类堆量。先锁定一个具体切口，再决定要不要开工。"
        if kind == "buried":
            link = "对应避坑：只做玩法、不做标题与题材钩子（高分低曝）"
        elif kind == "placeholder" and hit >= 1.0:
            link = "对应避坑：只做泛品类、缺具体切口与标题钩子"
        else:
            link = f"对应避坑：{_avoid_label(track)}"

    return {
        "side": side, "kind": kind, "name": name, "name_exact": exact,
        "date": r.get("date") or "", "off_period": fallback,
        "period_label": (f"{r.get('date')} 快报（跨期参考）" if fallback else "本期"),
        "rank": rank, "heat": heat, "rating": rating, "comments": comments,
        "tags": list(tags), "track": track,
        "verdict": verdict, "reasons": reasons[:5], "lesson": lesson, "link": link,
        "url": r.get("url") or "",
        "source_label": ("TapTap 制造每日快报" if r.get("source") == "daily_report"
                         else "作品详情页"),
        "highlight_note": note,
    }


# ---------------------------------------------------------------------------
# 三、已核实作品：具体游戏只来自作品详情页
# ---------------------------------------------------------------------------

def load_verified(path: str | Path | None = None) -> list[dict]:
    """读取已核实作品档案；每条都必须有作品页 URL，没档案就不点名。"""
    p = Path(path) if path else VERIFIED_FILE
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    games = data.get("games", []) if isinstance(data, dict) else []
    return [g for g in games if g.get("name") and g.get("url")]


def verified_meta(path: str | Path | None = None) -> dict:
    """档案的核实时间与口径说明，供关于页展示。"""
    p = Path(path) if path else VERIFIED_FILE
    if not p.is_file():
        return {"verified_at": None, "source": "", "method": "", "count": 0,
                "note": VERIFIED_NOTE}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"verified_at": None, "source": "", "method": "", "count": 0,
                "note": VERIFIED_NOTE}
    return {"verified_at": d.get("verified_at"), "source": d.get("source"),
            "method": d.get("method"), "count": len(d.get("games", [])),
            "note": VERIFIED_NOTE}


def _verified_track(g: dict, track_rows: list[dict]) -> str:
    """用作品页标签匹配赛道；匹配不到就留空，不硬塞进高机会赛道。"""
    joined = " ".join(g.get("tags") or [])
    names = {r["track"] for r in (track_rows or [])}
    hits = [t for t, kws in TRACK_RULES if any(k in joined for k in kws)]
    return next((t for t in hits if t in names), hits[0] if hits else "")


def verified_case_items(verified: list[dict], track_rows: list[dict] | None = None,
                        limit: int = 3) -> dict:
    """把已核实档案拆成机会证据 / 风险提示，字段兼容 case_cards。"""
    rows = track_rows or []
    by_track = {r["track"]: r for r in rows}
    good: list[dict] = []
    bad: list[dict] = []

    for g in verified or []:
        track = _verified_track(g, rows)
        tinfo = by_track.get(track, {})
        heat_num = float(g.get("heat_num") or 0)
        rating = g.get("rating")
        facts = [f"作品页显示热度 {g.get('heat') or '未提供'}、关注 {g.get('follow') or '未提供'}"]
        if rating is not None:
            facts.append(f"评分 {rating:.1f}（作品页直接显示）")
        else:
            facts.append("作品页未显示评分，榜单里的评分不作为本案例依据")
        if g.get("tags"):
            facts.append("作品页标签：" + "、".join(g["tags"]))
        if tinfo:
            facts.append(f"所属「{track}」机会分 {float(tinfo.get('score') or 0):.0f}，"
                         f"头部命中 {float(tinfo.get('hit_efficiency') or 0):.2f}×")
        if g.get("note"):
            facts.append(g["note"])
        item = {
            "name": g["name"], "date": g.get("release", ""),
            "off_period": False, "period_label": "作品页核实", "rank": None,
            "heat": None, "heat_text": g.get("heat"), "heat_num": heat_num,
            "rating": rating, "comments": None,
            "tags": list(g.get("tags") or []), "track": track,
            "url": g["url"], "source_label": "TapTap 作品页（已核实）",
            "verified": True, "app_id": g.get("app_id"),
            "follow_text": g.get("follow"), "supplier": g.get("supplier"),
        }
        strong = (rating is not None and float(rating) >= 9.0) or heat_num >= 100000
        if strong:
            good.append(dict(item,
                verdict=("作品页高分且高曝光" if rating is not None else "作品页曝光跑通"),
                reasons=facts,
                lesson="可借鉴：用一句话讲清的具体场景做标题，玩法收敛到规则 / 数值 / 文本驱动；"
                       "本例标签与热度可在作品页直接核对。",
                link=f"对应机会：{track or '制造赛道'} · 作品页已核实"))
        else:
            bad.append(dict(item,
                verdict="作品页曝光偏低 / 评分缺位",
                reasons=facts,
                lesson="应避免：作品页没显示评分或热度偏低时，别拿榜单分数当结论；"
                       "先补齐标题钩子与标签覆盖，再决定是否投入。",
                link="对应避坑：榜单评分不等于作品页证据，先核对作品页再决策"))

    good.sort(key=lambda x: -(x["heat_num"] or 0))
    bad.sort(key=lambda x: (x["heat_num"] or 0))
    return {
        "has_heat": True, "good": good[:limit], "bad": bad[:limit],
        "off_period_count": len(good) + len(bad),
        "method": METHOD_NOTE, "coverage_note": VERIFIED_NOTE,
        "verified": True,
    }


def examples_for(verified: list[dict], track_rows: list[dict] | None = None,
                 prefer: str = "", limit: int = 2) -> list[dict]:
    """给洞察 / 建议配具体游戏例子：优先命中赛道，至少给一个已核实作品。"""
    rows = track_rows or []
    games = list(verified or [])
    if not games:
        return []
    scored = []
    for g in games:
        t = _verified_track(g, rows)
        s = 0
        if t and t == prefer:
            s += 10
        if g.get("rating") is not None:
            s += 3
        s += min(float(g.get("heat_num") or 0) / 100000, 3)
        scored.append((s, t, g))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _, t, g in scored[:limit]:
        metric = f"作品页热度 {g.get('heat') or '—'}"
        if g.get("follow"):
            metric += f" / 关注 {g['follow']}"
        if g.get("rating") is not None:
            metric += f" / 评分 {g['rating']}"
        why = g.get("note") or ("标签：" + "、".join(g.get("tags") or []))
        out.append({"name": g["name"], "url": g["url"], "track": t,
                    "metric": metric, "why": why, "verified": True})
    return out


def build_cases(records: list[dict], base: dict, *, median: float | None = None,
                peak: float | None = None, tracks: list[dict] | None = None,
                zero_rate: float | None = None, period: str = "",
                fallback: list[dict] | None = None, limit: int = 3,
                verified: list[dict] | None = None) -> dict:
    """为某一期日报 / 周报生成好坏案例。

    具体游戏只允许来自已核实的作品详情页档案；连写快报记录只用于统计口径，
    不再把切分出来的名称和指标当成具体作品案例。没有档案时宁可不点名。
    """
    vgames = load_verified() if verified is None else verified
    if vgames:
        return verified_case_items(vgames, tracks, limit)
    return {"period": period, "has_heat": False, "good": [], "bad": [],
            "off_period_count": 0, "method": METHOD_NOTE,
            "coverage_note": "未找到已核实作品档案，本期不点名具体游戏。",
            "verified": False}

    # 以下为历史实现（连写快报切分），保留作数据回退参考，正常路径不再执行。
    highlights = base.get("highlights", [])
    track_map = {t["track"]: t for t in (tracks or [])}
    daily = [r for r in records if r.get("source") == "daily_report"]
    heat = [r for r in daily if r.get("heat") is not None]
    has_heat = bool(heat)
    pool = heat if has_heat else daily

    if median is None and heat:
        median = statistics.median([float(r["heat"]) for r in heat])
    if peak is None and heat:
        peak = max(float(r["heat"]) for r in heat)

    ctx = {"median": median, "peak": peak, "zero_rate": zero_rate,
           "track_map": track_map, "highlights": highlights, "fallback": False}
    good_specs, bad_specs = _picker(pool, median, peak, limit, highlights)

    items_good = [_case_item(r, k, "good", ctx) for r, k in good_specs]
    items_bad = [_case_item(r, k, "bad", ctx) for r, k in bad_specs]

    off = 0
    if (len(items_good) < limit or len(items_bad) < limit) and fallback:
        fb = [r for r in fallback if r.get("source") == "daily_report" and r.get("heat") is not None]
        if fb:
            heats = [float(r["heat"]) for r in fb]
            fmed, fpeak = statistics.median(heats), max(heats)
            # 跨期案例必须按它自己那一天的口径描述，否则「当日中位 / 纯占位率」会张冠李戴
            official = {x["date"]: x for x in base.get("evidence", {}).get("daily_stats", [])}
            by_date: dict[str, list[float]] = defaultdict(list)
            for r in fb:
                by_date[r.get("date") or ""].append(float(r["heat"]))
            date_ctx: dict[str, dict] = {}
            for dd, hs in by_date.items():
                o = official.get(dd, {})
                date_ctx[dd] = {"median": o.get("median") or statistics.median(hs),
                                "peak": o.get("peak") or max(hs),
                                "zero_rate": o.get("zero_rate")}

            def fctx_for(r: dict) -> dict:
                return {"track_map": track_map, "highlights": highlights,
                        "fallback": True, **date_ctx.get(r.get("date") or "", {})}

            g2, b2 = _picker(fb, fmed, fpeak, limit, highlights)
            seen = {r.get("id") for r, _ in good_specs + bad_specs}
            for r, k in g2:
                if len(items_good) >= limit:
                    break
                if r.get("id") not in seen:
                    seen.add(r.get("id"))
                    items_good.append(_case_item(r, k, "good", fctx_for(r)))
                    off += 1
            for r, k in b2:
                if len(items_bad) >= limit:
                    break
                if r.get("id") not in seen:
                    seen.add(r.get("id"))
                    items_bad.append(_case_item(r, k, "bad", fctx_for(r)))
                    off += 1

    return {
        "period": period, "has_heat": has_heat,
        "median": median, "peak": peak,
        "good": items_good, "bad": items_bad,
        "off_period_count": off,
        "method": METHOD_NOTE,
        "coverage_note": (
            "本期含完整快报热度口径，案例取自本期榜单。" if has_heat else
            "本期为轻量快照（无热度 / 评论口径），无法判定流量成败；"
            "以下标注「跨期参考」的案例来自含热度的历史快报，仅用于说明同类情形。"),
    }
