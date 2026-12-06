# -*- coding: utf-8 -*-
"""分析层：把标准记录变成「品类机会分」与「可执行开发方向」。

核心判断（来自 TapTap 制造每日快报反复出现的现象）：
    供给多 ≠ 回报高。一天涌入 10 款知识问答，第 17 名往后普遍低热度；
    只剩 2 款时反而出了 9.3 分头部。
因此模型把「单位供给回报」与「头部命中效率」放在最高权重，
并对「高供给 + 低命中」的赛道直接打红海标记。
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any

from .config import (WEIGHTS, MIN_SUPPLY, MAKER_FIT, MAKER_FIT_NOTE,
                     DIRECTIONS, AVOID_LIST, NORMALIZE)


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _rank_norm(values: dict[str, float]) -> dict[str, float]:
    """按名次百分位归一化到 0~1（并列取平均名次）。"""
    if not values:
        return {}
    ordered = sorted(values.items(), key=lambda kv: kv[1])
    out: dict[str, float] = {}
    i = 0
    n = len(ordered)
    while i < n:
        j = i
        while j + 1 < n and abs(ordered[j + 1][1] - ordered[i][1]) < 1e-9:
            j += 1
        avg_rank = (i + j) / 2
        pct = 0.5 if n == 1 else avg_rank / (n - 1)
        for k in range(i, j + 1):
            out[ordered[k][0]] = pct
        i = j + 1
    return out


def _minmax_norm(values: dict[str, float]) -> dict[str, float]:
    lo, hi = min(values.values()), max(values.values())
    if hi - lo < 1e-9:
        return {k: 0.5 for k in values}
    return {k: (v - lo) / (hi - lo) for k, v in values.items()}


def _norm(values: dict[str, float]) -> dict[str, float]:
    return _minmax_norm(values) if NORMALIZE == "minmax" else _rank_norm(values)


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def _tier(score: float) -> str:
    if score >= 68:
        return "S"
    if score >= 55:
        return "A"
    if score >= 42:
        return "B"
    return "C"


# ---------------------------------------------------------------------------
# 主分析
# ---------------------------------------------------------------------------

def analyze(snapshot: dict) -> dict:
    records = snapshot.get("records", [])
    evidence = snapshot.get("evidence", {})
    highlights = snapshot.get("highlights", [])

    # 热度/排名类指标只取每日快报样本（口径一致），其余来源用于口碑与供给参考
    daily = [r for r in records if r.get("source") == "daily_report" and r.get("heat") is not None]
    rated = [r for r in records if r.get("rating") is not None]

    by_date: dict[str, list[dict]] = defaultdict(list)
    for r in daily:
        by_date[r.get("date") or "unknown"].append(r)

    total = len(daily)
    total_top = 0
    for d, rs in by_date.items():
        total_top += sum(1 for r in rs if (r.get("rank") or 999) <= 10)

    # ---- 按赛道聚合 ----
    agg: dict[str, dict] = defaultdict(lambda: {
        "n": 0, "heat_sum": 0.0, "heat_weighted": 0.0, "heats": [], "top10": 0,
        "rated": [], "rated_daily": 0, "comments": [], "by_date": defaultdict(int),
        "tags": defaultdict(int), "names": [],
    })
    latest = max(by_date) if by_date else ""
    for r in daily:
        # 一款游戏可同时归属多个赛道；最近统计日的热度加权 1.5×，
        # 让「只在早期出现过、近期退潮」的赛道自动降权。
        weight = 1.5 if r.get("date") == latest else 1.0
        for t in (r.get("tracks") or [r["track"]]):
            a = agg[t]
            a["n"] += 1
            h = float(r.get("heat") or 0)
            a["heat_sum"] += h
            a["heat_weighted"] += h * weight
            a["heats"].append(h)
            if (r.get("rank") or 999) <= 10:
                a["top10"] += 1
            if r.get("rating") is not None:
                a["rated"].append(float(r["rating"]))
                a["rated_daily"] += 1
            if r.get("comments") is not None:
                a["comments"].append(float(r["comments"]))
            a["by_date"][r.get("date") or "unknown"] += 1
            for tg in r.get("tags", []):
                a["tags"][tg] += 1
            a["names"].append(r.get("name", ""))

    # 补充其它来源的评分（标签页/日历/榜单），用于口碑指标更稳
    for r in rated:
        if r.get("source") == "daily_report":
            continue
        for t in (r.get("tracks") or [r["track"]]):
            if t in agg:
                agg[t]["rated"].append(float(r["rating"]))

    tracks: list[dict] = []
    for t, a in agg.items():
        n = a["n"]
        if n < MIN_SUPPLY:
            continue
        share = n / total if total else 0
        top10_share_of_all = a["top10"] / total_top if total_top else 0
        hit = (top10_share_of_all / share) if share > 0 else 0
        yld = a["heat_sum"] / n
        # 开分率只按每日快报样本算；均分则合并外部来源评分以提高代表性
        rating_cov = a["rated_daily"] / max(n, 1)
        rating_mean = statistics.mean(a["rated"]) if a["rated"] else 0.0
        comments_mean = statistics.mean(a["comments"]) if a["comments"] else 0.0
        med = statistics.median(a["heats"]) if a["heats"] else 0.0
        dates = sorted(a["by_date"])
        trend = 0.0
        if len(dates) >= 2:
            first = a["by_date"][dates[0]] / max(len(by_date[dates[0]]), 1)
            last = a["by_date"][dates[-1]] / max(len(by_date[dates[-1]]), 1)
            trend = last - first
        tracks.append({
            "track": t, "supply": n, "share": share,
            "heat_sum": a["heat_sum"], "heat_weighted": a["heat_weighted"],
            "heat_mean": yld, "heat_median": med,
            "top10": a["top10"], "hit_efficiency": hit,
            "yield": yld, "rating_coverage": rating_cov,
            "rating_mean": rating_mean, "comments_mean": comments_mean,
            "maker_fit": MAKER_FIT.get(t, MAKER_FIT["其他"]),
            "trend": trend, "top_tags": sorted(a["tags"].items(), key=lambda kv: -kv[1])[:6],
        })

    if not tracks:
        return {"error": "样本不足，无法计算品类机会分（检查 snapshot.records）"}

    # ---- 归一化 & 打分 ----
    def col(key: str) -> dict[str, float]:
        return {t["track"]: t[key] for t in tracks}

    n_yield = _norm(col("yield"))
    n_hit = _norm({t["track"]: t["hit_efficiency"] for t in tracks})
    n_demand = _norm({t["track"]: 0.6 * t["heat_weighted"] + 0.4 * t["heat_mean"] for t in tracks})
    n_share = _norm(col("share"))
    n_cov = _norm(col("rating_coverage"))
    n_rating = _norm(col("rating_mean"))
    n_comments = _norm(col("comments_mean"))
    n_eng = {t["track"]: 0.5 * n_cov[t["track"]] + 0.3 * n_rating[t["track"]] + 0.2 * n_comments[t["track"]]
             for t in tracks}

    for t in tracks:
        k = t["track"]
        parts = {
            "yield": n_yield[k], "hit": n_hit[k], "demand": n_demand[k],
            "blue_ocean": 1 - n_share[k], "engagement": n_eng[k],
            "maker_fit": t["maker_fit"],
        }
        t["parts"] = {name: round(v, 3) for name, v in parts.items()}
        t["score"] = round(100 * sum(WEIGHTS[name] * v for name, v in parts.items()), 1)
        t["tier"] = _tier(t["score"])

        # 风险 / 机会标记
        flags = []
        if t["share"] >= 0.20 and t["hit_efficiency"] < 1.0:
            flags.append({"type": "red", "text": "堆量红海：供给占比高但头部命中效率 < 1"})
        if t["hit_efficiency"] >= 1.5 and t["share"] <= 0.15:
            flags.append({"type": "green", "text": "低供给高命中：少量作品抢到更多头部席位"})
        if t["rating_mean"] >= 8.5 and t["heat_mean"] < statistics.mean([x["heat_mean"] for x in tracks]):
            flags.append({"type": "green", "text": "高分低曝：口碑好但平均热度偏低，存在被埋没空间"})
        if t["trend"] <= -0.05:
            flags.append({"type": "amber", "text": "供给退潮：近期新品占比明显下降"})
        elif t["trend"] >= 0.05:
            flags.append({"type": "amber", "text": "供给升温：近期新品占比上升，注意拥挤"})
        if t["maker_fit"] < 0.65:
            flags.append({"type": "amber", "text": "AI 实现风险：玩法对生成式开发不够友好"})
        t["flags"] = flags

        # 自动生成的证据句
        t["evidence"] = (
            f"样本 {n} 款（占 {_pct(t['share'])}），累计热度 {t['heat_sum']:.0f}、"
            f"单款均热 {t['heat_mean']:.0f}；进入当日 Top10 共 {t['top10']} 款，"
            f"头部命中效率 {t['hit_efficiency']:.2f}×；开分率 {_pct(t['rating_coverage'])}、"
            f"均分 {t['rating_mean']:.2f}；AI 适配 {t['maker_fit']:.2f}。"
        )

    tracks.sort(key=lambda x: -x["score"])
    score_by_track = {t["track"]: t for t in tracks}

    # ---- 方向排序 ----
    directions = []
    for d in DIRECTIONS:
        s = score_by_track.get(d["track"])
        fallback = d.get("fallback_score")
        item = dict(d)
        item["track_score"] = s["score"] if s else float(fallback or 0)
        item["tier"] = s["tier"] if s else ("B" if fallback else "—")
        item["estimated"] = s is None
        basis = s["evidence"] if s else "该方向在热度样本中没有对应赛道，未参与模型计算。"
        if d.get("data_note"):
            basis += " " + d["data_note"]
        item["data_basis"] = basis
        item["flags"] = s["flags"] if s else []
        directions.append(item)
    directions.sort(key=lambda x: -x["track_score"])

    # ---- 每日趋势 ----
    daily_stats = []
    for d in sorted(by_date):
        rs = by_date[d]
        heats = [float(r["heat"]) for r in rs]
        opened = sum(1 for r in rs if r.get("rating") is not None)
        zero = sum(1 for r in rs if (r.get("comments") or 0) == 0 and r.get("rating") is None)
        daily_stats.append({
            "date": d, "new": len(rs), "median": statistics.median(heats),
            "mean": statistics.mean(heats), "peak": max(heats),
            "open_rate": opened / len(rs), "zero_rate": zero / len(rs),
        })
    # 用快报正文里的官方口径覆盖（更准确）
    official = evidence.get("daily_stats", [])
    if official:
        by_official = {x["date"]: x for x in official}
        for row in daily_stats:
            if row["date"] in by_official:
                row.update(by_official[row["date"]])
                row["official"] = True

    # ---- 概览 ----
    summary = {
        "sample_total": len(records),
        "daily_sample": len(daily),
        "rated_total": len(rated),
        "dates": sorted(by_date),
        "source_count": len({r.get("source") for r in records}),
        "track_count": len(tracks),
        "top_track": tracks[0]["track"] if tracks else "—",
        "top_score": tracks[0]["score"] if tracks else 0,
        "open_rate_avg": (statistics.mean([r["open_rate"] for r in daily_stats]) if daily_stats else 0),
        "zero_rate_avg": (statistics.mean([r["zero_rate"] for r in daily_stats]) if daily_stats else 0),
    }

    # ---- 机会矩阵数据 ----
    matrix = [{
        "track": t["track"], "x": round(t["share"] * 100, 1),
        "y": round(t["yield"], 1), "r": round(max(6, t["score"] / 5), 1),
        "score": t["score"], "tier": t["tier"],
    } for t in tracks]

    return {
        "summary": summary,
        "tracks": tracks,
        "directions": directions,
        "avoid": AVOID_LIST,
        "daily_stats": daily_stats,
        "matrix": matrix,
        "benchmarks": highlights,
        "signals": evidence.get("platform_notes", []),
        "category_maps": evidence.get("category_maps", []),
        "evidence": evidence,
        "method": {
            "weights": WEIGHTS,
            "maker_fit_note": MAKER_FIT_NOTE,
            "formula": "机会分 = 100 × Σ(权重 × 归一化分项)；归一化默认按名次百分位。",
            "note": "热度仅代表平台曝光量，评分与评论才代表玩家真实参与；两者必须分开读。",
        },
    }
