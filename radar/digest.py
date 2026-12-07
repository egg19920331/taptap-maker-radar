# -*- coding: utf-8 -*-
"""日报 / 周报内容生成。

输出纯结构化数据，由 site.py 负责渲染。这样同一份内容既能生成网页，
也能通过 /api/latest 等接口被其它工具消费（例如推送到群、生成分享图）。
"""

from __future__ import annotations

import statistics
from typing import Any

from . import analyze as A
from . import cases as CS
from . import store as S
from .config import DIRECTIONS, MAKER_FIT, AVOID_LIST


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def _delta(cur: float | None, prev: float | None, is_rate: bool = False) -> dict:
    """比率类指标用百分点展示绝对变化，避免 0.08 被 :+.0f 打成 +0。"""
    if cur is None or prev is None:
        return {"abs": None, "pct": None, "text": "—"}
    diff = cur - prev
    p = (diff / prev) if prev else None
    arrow = "↑" if diff > 0 else ("↓" if diff < 0 else "→")
    ptext = f"{p * 100:+.0f}%" if p is not None else "—"
    if diff == 0:
        abs_text, ptext = ("0pp" if is_rate else "0"), "±0%"
    else:
        abs_text = f"{diff * 100:+.0f}pp" if is_rate else f"{diff:+.0f}"
    return {"abs": round(diff, 3), "pct": p, "text": f"{arrow} {abs_text}（{ptext}）"}


def _name_of(r: dict, highlights: list[dict]) -> tuple[str, bool]:
    """连写榜单的名称还原不了，用标杆清单精确匹配；匹配不上就如实标注。"""
    for h in highlights:
        if h.get("date") != r.get("date"):
            continue
        if h.get("heat") is not None and r.get("heat") is not None and abs(float(h["heat"]) - float(r["heat"])) < 0.5:
            return h["name"], True
        if h.get("rating") is not None and r.get("rating") is not None and abs(float(h["rating"]) - float(r["rating"])) < 0.05 and (r.get("heat") or 0) > 100:
            return h["name"], True
    raw = (r.get("name") or "").strip()
    return (raw[:14] + "…" if len(raw) > 14 else raw) or "未命名", False


def _analyze_day(day: dict, base: dict) -> dict:
    snap = {
        "records": day.get("records", []),
        "evidence": base.get("evidence", {}),
        "highlights": day.get("highlights", []),
    }
    try:
        return A.analyze(snap)
    except Exception:
        return {}


def daily_digest(date_str: str, days: dict[str, dict], base: dict,
                 fallback: list[dict] | None = None) -> dict:
    day = days[date_str]
    earlier = [d for d in sorted(days) if d < date_str]
    prev_date = earlier[-1] if earlier else None
    prev = days.get(prev_date, {}) if prev_date else {}
    stats, pstats = day.get("stats", {}), prev.get("stats", {})
    highlights = base.get("highlights", [])

    deltas = {k: _delta(stats.get(k), pstats.get(k), is_rate=k.endswith("_rate"))
              for k in ("new", "median", "mean", "peak", "open_rate", "zero_rate")}

    cmap, pcmap = day.get("category_map", {}), prev.get("category_map", {})
    keys = list(cmap)
    for k in pcmap:
        if k not in keys:
            keys.append(k)
    cdelta = {k: {"now": cmap.get(k, 0), "prev": pcmap.get(k, 0),
                  "delta": cmap.get(k, 0) - pcmap.get(k, 0)} for k in keys}

    daily_recs = [r for r in day["records"] if r.get("source") == "daily_report"]
    top = []
    for r in sorted(daily_recs, key=lambda x: (x.get("rank") or 999))[:10]:
        name, exact = _name_of(r, highlights)
        top.append({
            "rank": r.get("rank"), "name": name, "name_exact": exact,
            "heat": r.get("heat"), "comments": r.get("comments"),
            "rating": r.get("rating"), "tags": r.get("tags", []),
            "track": r.get("track", ""),
        })

    analysis = _analyze_day(day, base)
    tracks_all = analysis.get("tracks", [])
    tracks = tracks_all[:5]
    day_cases = CS.build_cases(
        day["records"], base, median=stats.get("median"), peak=stats.get("peak"),
        tracks=tracks_all, zero_rate=stats.get("zero_rate"),
        period=date_str, fallback=fallback)
    day_sources = CS.build_source_pages(day["records"])
    directions = analysis.get("directions", [])
    vgames = CS.load_verified()
    for dr in directions:
        dr["examples"] = CS.examples_for(vgames, tracks_all,
                                         prefer=dr.get("track", ""), limit=1)
    top_track = tracks[0]["track"] if tracks else ""
    matched = next((d for d in DIRECTIONS if d["track"] == top_track), None)

    # 自动信号
    signals: list[str] = []
    if stats.get("new"):
        if stats.get("heat_days"):
            signals.append(
                f"当日纳入 {stats['new']} 款作品，热度中位 {stats['median']}、峰值 {stats['peak']}；"
                f"开分率 {_pct(stats.get('open_rate'))}，零互动「纯占位」{_pct(stats.get('zero_rate'))}。")
        else:
            signals.append(
                f"当日收录 {stats['new']} 款作品（轻量快照，无热度口径）；"
                f"开分率 {_pct(stats.get('open_rate'))}，零互动「纯占位」{_pct(stats.get('zero_rate'))}。"
                "热度、峰值与曝光类机会分本期不参与比较。")
    if prev_date and deltas["new"]["pct"] is not None:
        heat_cmp = (f"热度中位 {deltas['median']['text']}。" if deltas["median"]["pct"] is not None
                    else "本期无热度口径，不做热度环比。")
        signals.append(f"对比上一个统计日 {prev_date}：新发/收录 {deltas['new']['text']}；{heat_cmp}"
                       "单日波动大，别拿一天下结论。")
    if cmap:
        biggest = max(cmap, key=cmap.get)
        signals.append(f"品类供给最多的是「{biggest}」{cmap[biggest]} 款；"
                       + (f"较上期变化 {cdelta[biggest]['delta']:+d}。" if prev_date else "")
                       + " 供给多不等于回报高，要看头部席位落在哪。")
    movers = sorted(cdelta.items(), key=lambda kv: -abs(kv[1]["delta"]))[:2] if prev_date else []
    for k, v in movers:
        if v["delta"]:
            signals.append(f"「{k}」供给从 {v['prev']} 款变为 {v['now']} 款（{v['delta']:+d}），"
                           "这类迁移往往比单日绝对值更能说明平台口味变化。")
    if top and any(w.get("rating") is not None for w in top):
        hot = max((w for w in top if w.get("heat") is not None), key=lambda w: w["heat"], default=None)
        good = max((w for w in top if w.get("rating") is not None), key=lambda w: w["rating"], default=None)
        if hot and good and hot["name"] != good["name"]:
            signals.append(f"热度第一是《{hot['name']}》（{hot['heat']:.0f}），评分最高是《{good['name']}》"
                           f"（{good['rating']:.1f}）——曝光与口碑要分开读。")
    if tracks:
        signals.append(f"当日机会分最高赛道：{top_track}（{tracks[0]['score']:.1f} 分，{tracks[0]['tier']} 级）。")

    coverage = ("完整快报：含热度、评论、评分、标签" if day.get("complete")
                else "轻量快照：仅含上架/评分/标签，无热度口径，不参与热度类指标")
    return {
        "type": "daily", "date": date_str, "week": day.get("week"),
        "prev_date": prev_date, "kind": day.get("kind"),
        "complete": day.get("complete"), "coverage": coverage,
        "stats": stats, "prev_stats": pstats, "deltas": deltas,
        "category_map": cmap, "category_delta": cdelta,
        "top_works": top, "signals": signals,
        "tracks": tracks, "direction": matched,
        "directions": directions[:3],
        "highlights": day.get("highlights", []),
        "sources": day.get("sources", []),
        "source_urls": day.get("source_urls", []),
        "count": day.get("count", 0),
        "cases": day_cases,
        "source_pages": day_sources,
        "avoid": AVOID_LIST,
    }


def weekly_digest(week_key: str, weeks: dict[str, dict], days: dict[str, dict],
                  base: dict, fallback: list[dict] | None = None) -> dict:
    week = weeks[week_key]
    dates = week["dates"]
    prev_keys = [k for k in sorted(weeks) if k < week_key]
    prev_key = prev_keys[-1] if prev_keys else None
    prev_week = weeks.get(prev_key) if prev_key else None

    combined: list[dict] = []
    cmap: dict[str, int] = {}
    for d in dates:
        combined.extend(days[d].get("records", []))
        for k, v in days[d].get("category_map", {}).items():
            cmap[k] = cmap.get(k, 0) + v
    cmap = dict(sorted(cmap.items(), key=lambda kv: -kv[1]))
    pcmap: dict[str, int] = {}
    if prev_week:
        for d in prev_week["dates"]:
            for k, v in days[d].get("category_map", {}).items():
                pcmap[k] = pcmap.get(k, 0) + v
    keys = list(cmap)
    for k in pcmap:
        if k not in keys:
            keys.append(k)
    cdelta = {k: {"now": cmap.get(k, 0), "prev": pcmap.get(k, 0),
                  "delta": cmap.get(k, 0) - pcmap.get(k, 0)} for k in keys}

    snapshots = [days[d].get("stats", {}) for d in dates]
    daily_recs = [r for r in combined if r.get("source") == "daily_report" and r.get("heat") is not None]
    medians = [s["median"] for s in snapshots if s.get("median") is not None]
    open_rates = [s["open_rate"] for s in snapshots if s.get("open_rate") is not None]
    zero_rates = [s["zero_rate"] for s in snapshots if s.get("zero_rate") is not None]
    summary = {
        "days": len(dates), "coverage": week.get("coverage", 0),
        "complete_days": week.get("complete_days", 0),
        "total_records": week.get("total_records", 0),
        "total_new": sum(s.get("new", 0) for s in snapshots),
        "avg_median": round(statistics.mean(medians), 1) if medians else None,
        "peak": max([s.get("peak") for s in snapshots if s.get("peak") is not None], default=None),
        "open_rate": round(statistics.mean(open_rates), 3) if open_rates else None,
        "zero_rate": round(statistics.mean(zero_rates), 3) if zero_rates else None,
    }

    analysis: dict = {}
    if len(daily_recs) >= 8:
        try:
            analysis = A.analyze({
                "records": combined, "evidence": base.get("evidence", {}),
                "highlights": base.get("highlights", []),
            })
        except Exception:
            analysis = {}
    tracks = analysis.get("tracks", [])
    week_cases = CS.build_cases(
        combined, base, median=summary.get("avg_median"), peak=summary.get("peak"),
        tracks=tracks, zero_rate=summary.get("zero_rate"),
        period=week_key, fallback=fallback)
    week_sources = CS.build_source_pages(combined)
    directions = analysis.get("directions", [])[:4]
    if not directions:
        directions = sorted(
            [dict(d, track_score=0, tier="—", data_basis=d["why"], flags=[], estimated=True)
             for d in DIRECTIONS], key=lambda d: -MAKER_FIT.get(d["track"], 0.5))[:4]
    vgames = CS.load_verified()
    for dr in directions:
        dr["examples"] = CS.examples_for(vgames, tracks,
                                         prefer=dr.get("track", ""), limit=1)

    # 被埋没的高分：口碑在线但热度低于同期中位
    buried = []
    if daily_recs and medians:
        bench = statistics.mean(medians)
        for r in daily_recs:
            if r.get("rating") is not None and float(r["rating"]) >= 8.5 and float(r.get("heat") or 0) < bench:
                name, exact = _name_of(r, base.get("highlights", []))
                buried.append({"name": name, "name_exact": exact, "date": r.get("date"),
                               "rating": r["rating"], "heat": r["heat"],
                               "tags": r.get("tags", [])})
        buried.sort(key=lambda x: -(x["rating"] or 0))
    # 用人工核对的标杆清单补全更可靠的展示名
    for b in buried:
        for h in base.get("highlights", []):
            if h.get("heat") == b["heat"] and h.get("date") == b["date"]:
                b["name"], b["name_exact"] = h["name"], True
                break

    rising = sorted([(k, v) for k, v in cdelta.items() if v["delta"] > 0], key=lambda kv: -kv[1]["delta"])[:3]
    falling = sorted([(k, v) for k, v in cdelta.items() if v["delta"] < 0], key=lambda kv: kv[1]["delta"])[:3]

    signals = [
        f"本周（{week['start']} ~ {week['end']}）收录 {len(dates)} 个统计日 / {summary['total_records']} 条记录，"
        f"其中 {summary['complete_days']} 天为含热度的完整快报，数据完整度 {_pct(week.get('coverage'))}。",
    ]
    if summary["avg_median"] is not None:
        signals.append(f"日均热度中位 {summary['avg_median']}、峰值 {summary['peak']}；"
                       f"平均开分率 {_pct(summary['open_rate'])}、零互动占比 {_pct(summary['zero_rate'])}。")
    else:
        signals.append("本期没有含热度的完整快报，热度类指标留空；"
                       f"平均开分率 {_pct(summary['open_rate'])}，方向建议为经验估值，请结合后续完整快报复核。")
    if rising:
        signals.append("供给升温：" + "、".join(f"{k} +{v['delta']}" for k, v in rising) + "。升温赛道要留意拥挤。")
    if falling:
        signals.append("供给退潮：" + "、".join(f"{k} {v['delta']}" for k, v in falling) + "。退潮可能意味着口味转移，也可能意味着竞争变小。")
    if tracks:
        signals.append("本周机会分前三：" + "、".join(f"{t['track']} {t['score']:.0f}" for t in tracks[:3]) + "。")
    if buried:
        signals.append(f"发现 {len(buried)} 款「高分低曝」作品，质量在线却没推开，值得研究标题与题材钩子。")
    if week.get("coverage", 0) < 0.5:
        signals.append("本期数据完整度不足一半，结论请当作方向参考而非定论；接入在线采集后会自动补齐。")

    return {
        "type": "weekly", "week": week_key, "start": week["start"], "end": week["end"],
        "dates": dates, "prev_week": prev_key, "coverage": week.get("coverage", 0),
        "summary": summary, "category_map": cmap, "category_delta": cdelta,
        "rising": rising, "falling": falling, "tracks": tracks,
        "directions": directions, "buried": buried[:8], "signals": signals,
        "avoid": AVOID_LIST,
        "cases": week_cases,
        "source_pages": week_sources,
        "data_note": (
            "周报按 ISO 自然周聚合已有统计日；缺数据的日期不会被伪造，"
            "完整度 = 有数据天数 / 7。" if week.get("coverage", 0) < 1 else "本周 7 天数据齐全。"),
    }


def build_all(days: dict[str, dict], base: dict) -> dict:
    weeks = S.weeks_of(days)
    # 全站汇总：当最新一周/最新一日都缺少含热度样本时，首页用这份长期结构兜底，
    # 并明确标注口径，避免首页出现空白图表或用轻量快照硬算机会分。
    all_records = [r for day in days.values() for r in day.get("records", [])]
    try:
        overall = A.analyze({
            "records": all_records,
            "evidence": base.get("evidence", {}),
            "highlights": base.get("highlights", []),
        })
        overall_tracks = overall.get("tracks", [])
    except Exception:
        overall_tracks = []
    return {
        "days": {d: daily_digest(d, days, base, all_records) for d in sorted(days)},
        "weeks": {w: weekly_digest(w, weeks, days, base, all_records) for w in sorted(weeks)},
        "weeks_meta": weeks,
        "latest_day": S.latest(days),
        "latest_week": max(weeks) if weeks else None,
        "overall_tracks": overall_tracks,
        "overall_count": len(all_records),
        "source_catalog": CS.site_source_catalog(),
        "case_method": CS.METHOD_NOTE,
        "verified_games": CS.load_verified(),
        "verified_meta": CS.verified_meta(),
        "generated_at": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
    }
