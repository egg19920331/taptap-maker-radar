# -*- coding: utf-8 -*-
"""日数据归档层。

把标准记录按「统计日」切片成 data/days/YYYY-MM-DD.json，作为日报与周报
唯一的数据底座。新数据（在线抓取 / 手工导入）通过 ingest_* 增量写入，
已存在的日期做合并去重，绝不覆盖或伪造历史。
"""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path


def _iso_week(d: str) -> tuple[str, str, str]:
    """返回 (周键, 周一, 周日)。周键形如 2026-W35。"""
    dt = date.fromisoformat(d)
    monday = dt - timedelta(days=dt.weekday())
    sunday = monday + timedelta(days=6)
    iso = dt.isocalendar()
    return f"{iso.year}-W{iso.week:02d}", monday.isoformat(), sunday.isoformat()


def _stats_for(records: list[dict], official: dict | None = None) -> dict:
    heats = [float(r["heat"]) for r in records if r.get("heat") is not None]
    opened = sum(1 for r in records if r.get("rating") is not None)
    zero = sum(1 for r in records
               if (r.get("comments") or 0) == 0 and r.get("rating") is None)
    base = {
        "new": len(records),
        "median": round(statistics.median(heats), 1) if heats else None,
        "mean": round(statistics.mean(heats), 1) if heats else None,
        "peak": round(max(heats), 1) if heats else None,
        "open_rate": round(opened / len(records), 3) if records else 0,
        "zero_rate": round(zero / len(records), 3) if records else 0,
        "heat_days": len(heats),
    }
    if official:
        base.update({k: v for k, v in official.items() if k != "date"})
        base["official"] = True
    return base


def _category_map(records: list[dict]) -> dict[str, int]:
    """主标签分布，口径对齐快报「品类地图」。"""
    c: Counter[str] = Counter()
    for r in records:
        tags = r.get("tags") or []
        if tags:
            c[tags[0]] += 1
    return dict(c.most_common())


def build_days(snapshot: dict, base: dict | None = None) -> dict[str, dict]:
    """从 snapshot.json 生成按日归档。"""
    base = base or {}
    official_by_date = {x["date"]: x for x in base.get("evidence", {}).get("daily_stats", [])}
    highlights = base.get("highlights", [])
    grouped: dict[str, list[dict]] = defaultdict(list)
    for r in snapshot.get("records", []):
        d = r.get("date") or ""
        if not d:
            continue
        grouped[d].append(r)

    days: dict[str, dict] = {}
    for d, recs in grouped.items():
        daily = [r for r in recs if r.get("source") == "daily_report"]
        has_heat = any(r.get("heat") is not None for r in daily)
        sources = sorted({r.get("source") or "" for r in recs})
        hl = [h for h in highlights if h.get("date") == d]
        week_key, monday, sunday = _iso_week(d)
        days[d] = {
            "date": d,
            "week": week_key,
            "week_start": monday,
            "week_end": sunday,
            "records": recs,
            "count": len(recs),
            "daily_count": len(daily),
            "complete": bool(has_heat and len(daily) >= 10),
            "kind": "daily_report" if has_heat else "calendar_snapshot",
            "sources": sources,
            "stats": _stats_for(daily or recs, official_by_date.get(d)),
            "category_map": _category_map(daily or recs),
            "highlights": hl,
            "source_urls": sorted({r.get("url") for r in recs if r.get("url")}),
        }
    return dict(sorted(days.items()))


def save_days(days: dict[str, dict], days_dir: str | Path, prune: bool = True) -> Path:
    """写入按日归档。prune=True 时删除已不在归档中的日期文件，
    保证 --reset / 数据回退后磁盘与站点内容一致。"""
    p = Path(days_dir)
    p.mkdir(parents=True, exist_ok=True)
    for d, payload in days.items():
        (p / f"{d}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if prune:
        for f in p.glob("*.json"):
            if f.stem not in days:
                f.unlink()
    return p


def load_days(days_dir: str | Path) -> dict[str, dict]:
    p = Path(days_dir)
    if not p.exists():
        return {}
    out = {}
    for f in sorted(p.glob("*.json")):
        try:
            obj = json.loads(f.read_text(encoding="utf-8"))
            if obj.get("date"):
                out[obj["date"]] = obj
        except (json.JSONDecodeError, OSError):
            continue
    return out


def merge_records(old: list[dict], new: list[dict]) -> tuple[list[dict], int]:
    """按 (id, name) 去重合并，返回 (合并结果, 新增条数)。"""
    seen = {(r.get("id"), r.get("name")) for r in old}
    merged = list(old)
    added = 0
    for r in new:
        key = (r.get("id"), r.get("name"))
        if key in seen:
            continue
        seen.add(key)
        merged.append(r)
        added += 1
    return merged, added


def ingest_payload(payload: dict, days: dict[str, dict], base: dict | None = None,
                   default_date: str | None = None) -> list[str]:
    """把一次抓取/导入的数据并入归档，返回有变化的日期列表。"""
    base = base or {}
    official_by_date = {x["date"]: x for x in base.get("evidence", {}).get("daily_stats", [])}
    highlights = base.get("highlights", [])
    grouped: dict[str, list[dict]] = defaultdict(list)
    for r in payload.get("records", []):
        d = r.get("date") or default_date
        if not d:
            continue
        grouped[d].append(r)

    changed: list[str] = []
    for d, fresh in grouped.items():
        existing = days.get(d, {}).get("records", [])
        merged, added = merge_records(existing, fresh)
        if added == 0 and d in days:
            continue
        daily = [r for r in merged if r.get("source") == "daily_report"]
        has_heat = any(r.get("heat") is not None for r in daily)
        week_key, monday, sunday = _iso_week(d)
        days[d] = {
            "date": d, "week": week_key, "week_start": monday, "week_end": sunday,
            "records": merged, "count": len(merged), "daily_count": len(daily),
            "complete": bool(has_heat and len(daily) >= 10),
            "kind": "daily_report" if has_heat else "calendar_snapshot",
            "sources": sorted({r.get("source") or "" for r in merged}),
            "stats": _stats_for(daily or merged, official_by_date.get(d)),
            "category_map": _category_map(daily or merged),
            "highlights": [h for h in highlights if h.get("date") == d],
            "source_urls": sorted({r.get("url") for r in merged if r.get("url")}),
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        changed.append(d)
    return changed


def weeks_of(days: dict[str, dict]) -> dict[str, dict]:
    """按 ISO 周分组，供周报使用。"""
    weeks: dict[str, dict] = {}
    for d, day in days.items():
        key = day.get("week") or _iso_week(d)[0]
        w = weeks.setdefault(key, {
            "week": key, "start": day.get("week_start") or _iso_week(d)[1],
            "end": day.get("week_end") or _iso_week(d)[2], "dates": [], "days": {},
        })
        w["dates"].append(d)
        w["days"][d] = day
    for w in weeks.values():
        w["dates"].sort()
        w["coverage"] = round(len(w["dates"]) / 7, 3)
        w["complete_days"] = sum(1 for d in w["dates"] if w["days"][d].get("complete"))
        w["total_records"] = sum(w["days"][d].get("count", 0) for d in w["dates"])
    return dict(sorted(weeks.items()))


def latest(days: dict[str, dict]) -> str | None:
    return max(days) if days else None
