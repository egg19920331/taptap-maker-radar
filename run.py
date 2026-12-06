#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TapTap 制造 · 选品机会雷达 · 命令行入口

    python3 run.py --help

一键跑通（内置真实快照 → 归档 → 日报/周报 → 站点）：

    python3 run.py all
    python3 run.py serve --port 8000
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from radar import analyze as A       # noqa: E402
from radar import config as C       # noqa: E402
from radar import digest as G       # noqa: E402
from radar import insights as INS   # noqa: E402
from radar import parse as P        # noqa: E402
from radar import report as R       # noqa: E402
from radar import site as T         # noqa: E402
from radar import store as S        # noqa: E402

D = ROOT / "data"
RAW = D / "raw"
BASE = D / "base.json"
SNAPSHOT = D / "snapshot.json"
ANALYSIS = D / "analysis.json"
REPORT = ROOT / "report.html"
LIVE = D / "live.json"
DAYS_DIR = D / "days"
BUNDLE = D / "bundle.json"
INSIGHTS = D / "insights.json"
STATE = D / "state.json"
SITE_DIR = ROOT / "site"


# ---------------------------------------------------------------------------
# 公共状态
# ---------------------------------------------------------------------------

def load_base() -> dict:
    if BASE.exists():
        return json.loads(BASE.read_text(encoding="utf-8"))
    return {"highlights": [], "evidence": {}}


def load_state() -> dict:
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_state(state: dict) -> None:
    D.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def now_local() -> datetime:
    """按 SCHEDULE 的时区取当前时间；缺 tzdata 时退回 UTC+8。"""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(C.SCHEDULE["timezone"]))
    except Exception:
        return datetime.now(timezone(timedelta(hours=8)))


def week_key_of(day: str) -> str:
    iso = date.fromisoformat(day).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def make_status(bundle: dict, state: dict | None = None) -> dict:
    state = state if state is not None else load_state()
    today = now_local().strftime("%Y-%m-%d")
    wk = week_key_of(today)
    return {
        "today": today,
        "today_ready": today in bundle["days"],
        "week_ready": wk in bundle["weeks"],
        "live_ok": state.get("live_ok"),           # None=未启用 / False=采集失败 / True=成功
        "last_fetch": state.get("last_fetch"),
        "last_daily": state.get("last_daily"),
        "last_weekly": state.get("last_weekly"),
        "last_tick": state.get("last_tick"),
        "days": len(bundle["days"]),
        "weeks": len(bundle["weeks"]),
        "latest_day": bundle.get("latest_day"),
        "latest_week": bundle.get("latest_week"),
    }


def rebuild_site(days: dict[str, dict], verbose: bool = True) -> tuple[dict, dict]:
    """归档 → 日报/周报 → 跨期规律 → 静态站点 → JSON 接口，一次做完。"""
    bundle = G.build_all(days, load_base())
    status = make_status(bundle)
    ins = INS.build_insights(bundle, load_base())
    S.save_days(days, DAYS_DIR)
    BUNDLE.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    INSIGHTS.write_text(json.dumps(ins, ensure_ascii=False, indent=2), encoding="utf-8")
    root = T.build_site(bundle, status, SITE_DIR, ins)
    if verbose:
        print(f"✓ 站点已生成：{root}  "
              f"（日报 {len(bundle['days'])} 期 / 周报 {len(bundle['weeks'])} 期 / "
              f"规律 {ins['meta']['total']} 条，最新 {bundle.get('latest_day')} · "
              f"{bundle.get('latest_week')}）")
        print(f"  一句话：{ins['headline']}")
    return bundle, status


def load_insights(bundle: dict) -> dict:
    """优先读归档的规律缓存（与 bundle 同批次才复用），否则即时重算。"""
    if INSIGHTS.exists():
        try:
            cached = json.loads(INSIGHTS.read_text(encoding="utf-8"))
            if cached.get("meta", {}).get("generated_at") == bundle.get("generated_at"):
                return cached
        except (json.JSONDecodeError, OSError):
            pass
    return INS.build_insights(bundle, load_base())


def days_from_snapshot() -> dict[str, dict]:
    return S.build_days(P.load_snapshot(SNAPSHOT), load_base())


def ensure_days(reset: bool = False) -> tuple[dict[str, dict], list[str]]:
    """载入归档，并增量合并内置快照。reset=True 时从零重建。"""
    base = load_base()
    if reset or not any(DAYS_DIR.glob("*.json")):
        days = S.build_days(P.load_snapshot(SNAPSHOT), base)
        return days, sorted(days)
    days = S.load_days(DAYS_DIR)
    snap = P.load_snapshot(SNAPSHOT)
    changed = S.ingest_payload({"records": snap.get("records", [])}, days, base)
    return days, changed


# ---------------------------------------------------------------------------
# 原有：一次性采集 / 解析 / 分析 / 报告
# ---------------------------------------------------------------------------

def cmd_fetch(args) -> None:
    from radar import fetch as F
    print("→ 在线采集 TapTap 公开数据 …")
    records, meta = F.fetch_all(
        days=args.days, cache_dir=D / "cache", proxy=args.proxy,
        cookie=args.cookie, enrich_limit=args.enrich, verbose=True,
    )
    base = load_base()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "meta": meta, "records": records,
        "highlights": base.get("highlights", []), "evidence": base.get("evidence", {}),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    state = load_state()
    state["live_ok"] = bool(records)
    state["last_fetch"] = now_local().isoformat(timespec="seconds")
    save_state(state)
    print(f"✓ 写入 {out}（{len(records)} 条）")
    if not records:
        print("⚠ 在线采集返回 0 条：常见于沙箱/境外 IP 被 WAF 拦截（HTTP 405），"
              "或站内接口结构变动。可配置 --proxy / --cookie，或直接用 python3 run.py all 跑内置真实快照。")


def cmd_parse(args) -> None:
    raw = Path(args.raw)
    records, meta = P.load_raw_dir(raw)
    base = load_base()
    P.save_snapshot(records, meta, base.get("highlights", []), args.out)
    snap = P.load_snapshot(args.out)
    snap["evidence"] = base.get("evidence", {})
    Path(args.out).write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ 解析 {len(meta)} 个原始文件 → {len(records)} 条标准记录，写入 {args.out}")
    for m in meta:
        print(f"    {m['file']}: {m['count']} 条")


def cmd_analyze(args) -> None:
    snap = P.load_snapshot(args.input)
    result = A.analyze(snap)
    if "error" in result:
        print("分析失败：", result["error"])
        sys.exit(1)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    s = result["summary"]
    print(f"✓ 分析完成：{s['sample_total']} 条样本 / {s['track_count']} 个赛道 → {args.out}")
    for t in result["tracks"][:6]:
        print(f"    {t['score']:5.1f}  {t['tier']}  {t['track']:<12} "
              f"供给 {t['supply']:>3}  命中 {t['hit_efficiency']:.2f}×  单款均热 {t['yield']:.0f}")


def cmd_report(args) -> None:
    result = json.loads(Path(args.input).read_text(encoding="utf-8"))
    meta = result.get("_meta", [])
    if not meta and SNAPSHOT.exists():
        meta = P.load_snapshot(SNAPSHOT).get("meta", [])
    path = R.write_report(result, meta, args.out)
    print(f"✓ 报告已生成：{path}")


def cmd_all(args) -> None:
    """一键：解析 → 分析 → 一次性报告 → 按日归档 → 日报/周报站点。"""
    print("→ 解析内置真实快照 …")
    cmd_parse(argparse.Namespace(raw=str(RAW), out=str(SNAPSHOT)))
    cmd_analyze(argparse.Namespace(input=str(SNAPSHOT), out=str(ANALYSIS)))
    cmd_report(argparse.Namespace(input=str(ANALYSIS), out=str(REPORT)))
    days, _ = ensure_days(reset=getattr(args, "reset", False))
    bundle, status = rebuild_site(days)
    print(f"  今日（{status['today']}）快报：{'已生成' if status['today_ready'] else '等待新数据（不伪造空白日报）'}")
    print(f"  本周周报：{'已生成' if status['week_ready'] else '待生成'}")
    print("→ 打开站点：python3 run.py serve --port 8000")


def cmd_import(args) -> None:
    """旧版导入：写成一个独立快照文件（不进按日归档）。"""
    recs = P.parse_csv(args.file)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": [{"file": Path(args.file).name, "date": "", "url": "", "count": len(recs)}],
                               "records": recs, "highlights": [], "evidence": {}},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ 导入 {len(recs)} 条 → {out}（如需进按日归档，请用 run.py ingest）")


# ---------------------------------------------------------------------------
# 新增：归档 / 站点 / 分期刊 / 调度 / 服务
# ---------------------------------------------------------------------------

def cmd_build(args) -> None:
    """从内置快照 + 已有归档重建全部网页。"""
    days, changed = ensure_days(reset=args.reset)
    if args.reset:
        print(f"→ 已从 snapshot.json 全新构建 {len(days)} 个统计日归档（自定义导入数据会被清除）")
    else:
        print(f"→ 增量合并内置快照，{len(changed)} 个日期有新增记录")
    rebuild_site(days)
    files = list(SITE_DIR.rglob("*"))
    print(f"  共 {len([f for f in files if f.is_file()])} 个文件，入口 {SITE_DIR / 'index.html'}")


def read_payload(path: Path) -> dict:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if suffix in (".csv", ".tsv"):
        return {"records": P.parse_csv(str(path))}
    raise SystemExit(f"不支持的文件格式：{path.suffix}（支持 .json / .csv）")


def cmd_ingest(args) -> None:
    """把一次抓取或自有 CSV 增量并入按日归档，并重建站点。"""
    path = Path(args.file)
    if not path.exists():
        raise SystemExit(f"文件不存在：{path}")
    payload = read_payload(path)
    recs = payload.get("records", [])
    if not isinstance(recs, list):
        raise SystemExit("payload.records 必须是数组")
    if args.date:
        for r in recs:
            if not r.get("date"):
                r["date"] = args.date
    days = S.load_days(DAYS_DIR)
    if not days:
        days = days_from_snapshot()
        print("→ 归档为空，先用内置快照建立基线")
    changed = S.ingest_payload(payload, days, load_base(), default_date=args.date)
    if changed:
        print(f"✓ 并入 {len(recs)} 条记录，{len(changed)} 个日期有变化：{', '.join(changed)}")
    else:
        print("· 没有新增记录（按 id+名称去重），仅重算已有内容，不制造空白日报")
    rebuild_site(days)


def _load_bundle() -> dict:
    if not BUNDLE.exists():
        days, _ = ensure_days(reset=False)
        bundle, _ = rebuild_site(days)
        return bundle
    return json.loads(BUNDLE.read_text(encoding="utf-8"))


def cmd_daily(args) -> None:
    bundle = _load_bundle()
    key = args.date or bundle.get("latest_day")
    d = bundle["days"].get(key) if key else None
    if not d:
        print(f"⚠ {key or '—'} 没有归档数据。已有日期：{', '.join(sorted(bundle['days']))}")
        return
    if args.json:
        print(json.dumps(d, ensure_ascii=False, indent=2))
        return
    s = d["stats"]
    print(f"【每日快报 {key}】{d['coverage']}  ·  {d['count']} 条记录  ·  {d['week']}")
    print(f"  一句话：{load_insights(bundle)['day_briefs'].get(key, '')}")
    print(f"  新发 {T.num(s.get('new'))} / 中位热度 {T.num(s.get('median'))} / 峰值 {T.num(s.get('peak'))} "
          f"/ 开分率 {T.pct(s.get('open_rate'))} / 纯占位 {T.pct(s.get('zero_rate'))}")
    for sig in d.get("signals", []):
        print(f"  · {sig}")
    if d.get("tracks"):
        print("  机会分：" + "、".join(f"{t['track']} {t['score']:.0f}" for t in d["tracks"][:5]))
    if d.get("direction"):
        dr = d["direction"]
        print(f"  建议方向：{dr.get('title') or dr.get('name') or dr.get('id', '—')}"
              f"（{dr.get('track', '—')} · 开发量 {dr.get('effort', '—')}）")
    print(f"  网页：{SITE_DIR / 'daily' / (key + '.html')}")


def cmd_weekly(args) -> None:
    bundle = _load_bundle()
    key = args.week or bundle.get("latest_week")
    w = bundle["weeks"].get(key) if key else None
    if not w:
        print(f"⚠ {key or '—'} 没有周报。已有周期：{', '.join(sorted(bundle['weeks']))}")
        return
    if args.json:
        print(json.dumps(w, ensure_ascii=False, indent=2))
        return
    s = w["summary"]
    print(f"【每周周报 {key}】{w['start']} ~ {w['end']}  ·  覆盖 {s['days']}/7 天  ·  "
          f"完整度 {T.pct(w['coverage'])}")
    print(f"  一句话：{load_insights(bundle)['week_briefs'].get(key, '')}")
    print(f"  {s['total_records']} 条记录 / 完整快报 {s['complete_days']} 天 / "
          f"日均中位 {T.num(s.get('avg_median'))} / 峰值 {T.num(s.get('peak'))}")
    for sig in w.get("signals", []):
        print(f"  · {sig}")
    if w.get("tracks"):
        print("  机会分：" + "、".join(f"{t['track']} {t['score']:.0f}" for t in w["tracks"][:5]))
    print(f"  网页：{SITE_DIR / 'weekly' / (key + '.html')}")


def cmd_status(args) -> None:
    bundle = _load_bundle()
    status = make_status(bundle)
    print(f"站点目录   {SITE_DIR}（{'已生成' if (SITE_DIR / 'index.html').exists() else '未生成'}）")
    print(f"归档       {status['days']} 期日报 / {status['weeks']} 期周报，最新 {status['latest_day']} · {status['latest_week']}")
    print(f"今日       {status['today']}，快报{'已生成' if status['today_ready'] else '等待新数据（不会伪造）'}")
    print(f"本周       {week_key_of(status['today'])}，周报{'已生成' if status['week_ready'] else '待生成'}")
    print(f"在线采集   {'成功' if status['live_ok'] else ('未启用' if status['live_ok'] is None else '最近失败')}，"
          f"最近抓取 {status['last_fetch'] or '—'}")
    print(f"调度       每日 {C.SCHEDULE['daily_time']} / 周{C.SCHEDULE['weekly_day']+1} "
          f"{C.SCHEDULE['weekly_time']}（{C.SCHEDULE['timezone']}），"
          f"上次 tick {status['last_tick'] or '—'}")
    ins = load_insights(bundle)
    print(f"规律       {ins['meta']['total']} 条 · {ins['meta']['days']} 个统计日 / "
          f"{ins['meta']['complete_days']} 天含热度口径")
    print(f"一句话     {ins['headline']}")
    for it in ins["items"][:3]:
        print(f"  {it['rank']}. [{it['kind_label']}] {it['title']}")
    print(f"JSON 接口  {SITE_DIR / 'api'}（latest / days / weeks / insights / search / status）")
    print("规律命令   python3 run.py insights [--kind 机会|风险|趋势|结构] [--json]")


def cmd_insights(args) -> None:
    """直接把跨期规律列出来，不必翻网页。"""
    bundle = _load_bundle()
    ins = load_insights(bundle)
    items = [it for it in ins["items"]
             if not args.kind or it["kind_label"] == args.kind][:args.limit]
    if args.json:
        print(json.dumps({"meta": ins["meta"], "headline": ins["headline"],
                          "items": items}, ensure_ascii=False, indent=2))
        return
    m = ins["meta"]
    print(f"【跨期规律】{m['total']} 条 · {m['days']} 个统计日 / {m['weeks']} 期周报 · "
          f"{m['complete_days']} 天含热度口径")
    print(f"  {ins['headline']}")
    print()
    for it in items:
        print(f"{it['rank']:2d}. [{it['kind_label']}] {it['score']:5.1f}  {it['metric']}  {it['title']}")
        print(f"     为什么：{it['why']}")
        print(f"     怎么做：{it['action']}")
        print(f"     依据　：{it['span']}（{'、'.join(it['periods']) or '全量归档'}） · "
              f"置信度 {it['confidence']}（{it['confidence_note']}）")
        print()
    print(f"  网页：{SITE_DIR / 'index.html'}  ·  接口：{SITE_DIR / 'api' / 'insights.json'}")


def cmd_tick(args) -> None:
    """供 cron / 后台线程调用的一次调度检查：到点才做事，全程幂等。"""
    state = load_state()
    now = now_local()
    today = now.strftime("%Y-%m-%d")
    hm = now.strftime("%H:%M")
    wk = week_key_of(today)
    due_daily = hm >= C.SCHEDULE["daily_time"] and state.get("last_daily") != today
    due_weekly = (now.weekday() == C.SCHEDULE["weekly_day"]
                  and hm >= C.SCHEDULE["weekly_time"]
                  and state.get("last_weekly") != wk)
    if args.force:
        due_daily = True
    if not (due_daily or due_weekly):
        if not args.quiet:
            print(f"· {now:%Y-%m-%d %H:%M} 调度检查：未到点或本期已执行，跳过（幂等）")
        return

    base = load_base()
    days = S.load_days(DAYS_DIR)
    if not days:
        days = days_from_snapshot()
    changed: list[str] = []

    # 1) 外部放进来的采集结果（幂等去重）
    if LIVE.exists() and args.use_live:
        try:
            payload = json.loads(LIVE.read_text(encoding="utf-8"))
            changed += S.ingest_payload(payload, days, base)
        except (json.JSONDecodeError, OSError) as ex:
            print(f"⚠ 读取 {LIVE.name} 失败：{ex}")

    # 2) 可选：主动在线抓一次（失败不影响既有归档）
    if args.fetch:
        from radar import fetch as F
        try:
            recs, meta = F.fetch_all(days=args.days, cache_dir=D / "cache",
                                     proxy=args.proxy, cookie=args.cookie,
                                     enrich_limit=0, verbose=False)
            state["live_ok"] = bool(recs)
            state["last_fetch"] = now.isoformat(timespec="seconds")
            if recs:
                LIVE.write_text(json.dumps({"meta": meta, "records": recs},
                                           ensure_ascii=False, indent=2), encoding="utf-8")
                changed += S.ingest_payload({"records": recs}, days, base)
                print(f"→ 在线采集 {len(recs)} 条，并入归档")
            else:
                print("→ 在线采集 0 条（WAF 405 / 接口变动），沿用已有归档，不伪造数据")
        except Exception as ex:
            state["live_ok"] = False
            state["last_fetch"] = now.isoformat(timespec="seconds")
            print(f"⚠ 在线采集异常：{ex}；沿用已有归档")

    # 3) 合并内置快照中的新条目（不会新增空日期）
    changed += S.ingest_payload({"records": P.load_snapshot(SNAPSHOT).get("records", [])},
                                days, base)
    changed = sorted(set(changed))

    if due_daily:
        state["last_daily"] = today
    if due_weekly:
        state["last_weekly"] = wk
    state["last_tick"] = now.isoformat(timespec="seconds")
    save_state(state)

    bundle, status = rebuild_site(days, verbose=not args.quiet)
    if not args.quiet:
        print(f"→ 触发：{'日报 ' if due_daily else ''}{'周报' if due_weekly else ''}"
              f"｜新增记录影响 {len(changed)} 个日期：{', '.join(changed) or '无'}")
        print(f"→ 今日快报：{'已生成' if status['today_ready'] else '无当日数据，未生成（不伪造空白日报）'}；"
              f"最新统计日 {status['latest_day']}")


class _Handler(SimpleHTTPRequestHandler):
    """静态文件 + 禁用缓存（站点重建后刷新即可看到新一期）。"""

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def log_message(self, fmt: str, *a) -> None:
        if getattr(self.server, "quiet", False):
            return
        super().log_message(fmt, *a)


def cmd_serve(args) -> None:
    if args.rebuild or not (SITE_DIR / "index.html").exists():
        print("→ 首次构建站点 …")
        cmd_build(argparse.Namespace(reset=False))

    tick_ns = argparse.Namespace(
        force=False, quiet=True, fetch=args.fetch, use_live=True,
        days=args.days, proxy=None, cookie=None,
    )

    def scheduler() -> None:
        while True:
            time.sleep(C.SCHEDULE["tick_interval"])
            try:
                cmd_tick(tick_ns)
            except Exception as ex:
                print(f"⚠ 后台调度异常：{ex}", flush=True)

    if not args.no_scheduler:
        threading.Thread(target=scheduler, daemon=True, name="radar-scheduler").start()

    handler = partial(_Handler, directory=str(SITE_DIR))
    httpd = ThreadingHTTPServer((args.host, args.port), handler)
    httpd.quiet = args.quiet_http
    url = f"http://{args.host}:{args.port}/"
    print(f"✓ 站点已启动：{url}")
    print(f"  调度：每日 {C.SCHEDULE['daily_time']} 快报 / 周{C.SCHEDULE['weekly_day']+1} "
          f"{C.SCHEDULE['weekly_time']} 周报（{C.SCHEDULE['timezone']}），"
          f"{'后台线程已开启' if not args.no_scheduler else '未开启后台调度'}"
          f"{'，在线采集已开启' if args.fetch else '，在线采集未开启（加 --fetch 启用）'}")
    print("  Ctrl+C 停止")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n→ 服务已停止")
    finally:
        httpd.server_close()


def cmd_refresh(args) -> None:
    """抓一次 → 并入归档 → 重建站点；在线不可用时回退内置快照。"""
    cmd_fetch(argparse.Namespace(days=args.days, proxy=args.proxy, cookie=args.cookie,
                                 enrich=args.enrich, out=str(LIVE)))
    live_data = json.loads(LIVE.read_text(encoding="utf-8"))
    base = load_base()
    days = S.load_days(DAYS_DIR)
    if not days:
        days = days_from_snapshot()

    if live_data.get("records"):
        changed = S.ingest_payload(live_data, days, base)
        cmd_analyze(argparse.Namespace(input=str(LIVE), out=str(D / "analysis_live.json")))
        cmd_report(argparse.Namespace(input=str(D / "analysis_live.json"), out=str(REPORT)))
        print(f"→ 在线数据并入 {len(changed)} 个日期：{', '.join(changed) or '无新增（已存在）'}")
    else:
        print("→ 在线数据为空（WAF 405 等），回退内置真实快照：重算已有归档，不新增空日期")
        cmd_parse(argparse.Namespace(raw=str(RAW), out=str(SNAPSHOT)))
        cmd_analyze(argparse.Namespace(input=str(SNAPSHOT), out=str(ANALYSIS)))
        cmd_report(argparse.Namespace(input=str(ANALYSIS), out=str(REPORT)))
    rebuild_site(days)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(
        prog="run.py", description="TapTap 制造 · 小游戏选品机会雷达（每日快报 / 每周周报站点）",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="常用：run.py all → run.py serve --port 8000 → 浏览器打开 http://127.0.0.1:8000")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("all", help="一键跑通：解析 → 分析 → 报告 → 日归档 → 日报/周报站点")
    p.add_argument("--reset", action="store_true", help="清空已有归档，从内置快照重建")
    p.set_defaults(func=cmd_all)

    p = sub.add_parser("build", help="重建按日归档 + 全部网页 + JSON 接口")
    p.add_argument("--reset", action="store_true", help="丢弃已有归档，完全从 snapshot.json 重建")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("serve", help="启动本地站点（含后台每日/每周调度）")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--rebuild", action="store_true", help="启动前强制重建站点")
    p.add_argument("--fetch", action="store_true", help="后台调度同时尝试在线采集（沙箱常被 WAF 拦截）")
    p.add_argument("--days", type=int, default=1, help="在线采集回溯天数")
    p.add_argument("--no-scheduler", action="store_true", help="只起静态服务，不开后台调度")
    p.add_argument("--quiet-http", action="store_true", help="不打印逐条 HTTP 访问日志")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("tick", help="一次调度检查（供 cron 调用，到点才生成，幂等）")
    p.add_argument("--force", action="store_true", help="忽略时间判断，立即执行一次")
    p.add_argument("--fetch", action="store_true", help="同时尝试在线采集")
    p.add_argument("--no-live", action="store_true", help="不读取 data/live.json")
    p.add_argument("--days", type=int, default=1)
    p.add_argument("--proxy", default=None)
    p.add_argument("--cookie", default=None)
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(func=cmd_tick, use_live=True)
    # --no-live 在解析后处理

    p = sub.add_parser("daily", help="查看指定日期的快报摘要")
    p.add_argument("--date", default=None, help="YYYY-MM-DD，缺省为最新一期")
    p.add_argument("--json", action="store_true", help="输出完整结构化 JSON")
    p.set_defaults(func=cmd_daily)

    p = sub.add_parser("weekly", help="查看指定 ISO 周的周报摘要")
    p.add_argument("--week", default=None, help="形如 2026-W35，缺省为最新一期")
    p.add_argument("--json", action="store_true", help="输出完整结构化 JSON")
    p.set_defaults(func=cmd_weekly)

    p = sub.add_parser("status", help="查看归档、规律、调度与在线采集状态")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("insights", help="直接列出跨期规律（一句结论 + 证据 + 建议）")
    p.add_argument("--kind", choices=["机会", "风险", "趋势", "结构"],
                   default=None, help="只看某一类结论")
    p.add_argument("--limit", type=int, default=12, help="最多输出几条（默认 12）")
    p.add_argument("--json", action="store_true", help="输出结构化 JSON")
    p.set_defaults(func=cmd_insights)

    p = sub.add_parser("ingest", help="把 JSON / CSV 增量并入按日归档并重建站点")
    p.add_argument("--file", required=True, help=".json（含 records 数组）或 .csv")
    p.add_argument("--date", default=None, help="给无日期记录补统计日 YYYY-MM-DD")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("refresh", help="在线抓一次 → 并入归档 → 重建站点与报告")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--proxy", default=None)
    p.add_argument("--cookie", default=None)
    p.add_argument("--enrich", type=int, default=20)
    p.set_defaults(func=cmd_refresh)

    p = sub.add_parser("fetch", help="在线采集 TapTap 公开数据")
    p.add_argument("--days", type=int, default=7, help="游戏日历回溯天数（默认 7）")
    p.add_argument("--proxy", default=None, help="代理地址，如 http://127.0.0.1:7890")
    p.add_argument("--cookie", default=None, help="可选 Cookie")
    p.add_argument("--enrich", type=int, default=20, help="补全详情的 app 数量")
    p.add_argument("--out", default=str(LIVE))
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("parse", help="解析 data/raw 下的原始文本")
    p.add_argument("--raw", default=str(RAW))
    p.add_argument("--out", default=str(SNAPSHOT))
    p.set_defaults(func=cmd_parse)

    p = sub.add_parser("analyze", help="计算品类机会分（一次性分析）")
    p.add_argument("--input", default=str(SNAPSHOT))
    p.add_argument("--out", default=str(ANALYSIS))
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("report", help="生成一次性单文件 HTML 报告")
    p.add_argument("--input", default=str(ANALYSIS))
    p.add_argument("--out", default=str(REPORT))
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("import", help="导入自有 CSV 为独立快照（旧版，不进按日归档）")
    p.add_argument("--file", required=True)
    p.add_argument("--out", default=str(D / "mine.json"))
    p.set_defaults(func=cmd_import)

    args = ap.parse_args()
    if not hasattr(args, "func"):
        ap.print_help()
        return
    if getattr(args, "no_live", False):
        args.use_live = False
    args.func(args)


if __name__ == "__main__":
    main()
