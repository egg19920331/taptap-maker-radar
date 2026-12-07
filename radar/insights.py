# -*- coding: utf-8 -*-
"""跨期规律挖掘层。

单期日报只能回答「今天发生了什么」，这一层回答「反复发生了什么」：
把散在多个统计日、多个 ISO 周里的数字，归纳成人一眼能扫完、且能直接照做的结论。

每条规律固定包含：
    一句结论 / 显著度 / 证据数字 / 涉及赛道与期数 / 为什么值得注意 / 该怎么做
由 site.py 渲染成紧凑编号榜，同时通过 api/insights.json 对外提供。
"""

from __future__ import annotations

import statistics
from collections import defaultdict

from . import cases as CS

KINDS = {
    "opportunity": {"label": "机会", "tone": "green"},
    "risk": {"label": "风险", "tone": "red"},
    "trend": {"label": "趋势", "tone": "blue"},
    "structure": {"label": "结构", "tone": "amber"},
}

# 每个类别最多保留几条，避免首页被同一类结论刷屏
PER_KIND = 4
MAX_ITEMS = 12


def _pct(x, digits: int = 0) -> str:
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def _add(out: list[dict], *, kind: str, title: str, score: float,
         metric: str, metric_label: str, evidence: list[str], tags: list[str],
         periods: list[str], why: str, action: str, link: str = "",
         confidence: str | None = None) -> None:
    ps = [p for p in periods if p]
    conf = confidence or ("高" if len(ps) >= 3 else ("中" if len(ps) == 2 else "低"))
    out.append({
        "kind": kind,
        "kind_label": KINDS[kind]["label"],
        "tone": KINDS[kind]["tone"],
        "title": title,
        "score": round(min(100.0, max(0.0, score)), 1),
        "metric": metric,
        "metric_label": metric_label,
        "evidence": evidence,
        "tags": tags,
        "periods": ps,
        "span": f"{len(ps)} 期" if ps else "全量归档",
        "why": why,
        "action": action,
        "confidence": conf,
        "link": link,
    })


def _confidence_note(conf: str) -> str:
    return {"高": "多期反复出现", "中": "两期佐证", "低": "单期信号，需继续观察"}[conf]


# ---------------------------------------------------------------------------
# 1. 供给 — 回报错位（本工具最核心的假设）
# ---------------------------------------------------------------------------

def _yield_gap(out: list[dict], overall: list[dict], periods: list[str]) -> None:
    for t in overall:
        track = t["track"]
        share, hit = t.get("share", 0), t.get("hit_efficiency", 0)
        supply, top10 = t.get("supply", 0), t.get("top10", 0)
        fit, sc = t.get("maker_fit", 0.5), t.get("score", 0)

        if share >= 0.15 and hit < 1.0:
            _add(out, kind="risk",
                 title=f"「{track}」堆了 {supply} 款（占 {_pct(share)}），头部却只拿到 {top10} 席",
                 score=62 + (1 - hit) * 40 + share * 60,
                 metric=f"{hit:.2f}×", metric_label="头部命中效率",
                 evidence=[f"供给 {supply} 款 / 占比 {_pct(share)}",
                           f"Top10 席位 {top10} 个",
                           f"单款均热 {t.get('yield', 0):.0f}",
                           f"机会分 {sc:.0f}（{t.get('tier', '—')} 级）"],
                 tags=[track, "供给拥挤"], periods=periods,
                 why="供给密度高但头部命中效率低于 1，意味着多投一款带来的边际曝光很小；"
                     "这类赛道最容易让 AI 批量生产变成自我竞争。",
                 action=f"不要做泛「{track}」。要么切到有具体职业/场景钩子的细分玩法，"
                        "要么把这个赛道当练手而非主攻。")
        elif share >= 0.15 and hit >= 1.2:
            _add(out, kind="opportunity",
                 title=f"「{track}」供给最多（{supply} 款 / {_pct(share)}），却仍有 {hit:.2f}× 头部命中",
                 score=64 + hit * 12 + sc * 0.15,
                 metric=f"{hit:.2f}×", metric_label="头部命中效率",
                 evidence=[f"供给 {supply} 款 / 占比 {_pct(share)}",
                           f"Top10 席位 {top10} 个",
                           f"单款均热 {t.get('yield', 0):.0f}",
                           f"机会分 {sc:.0f}（{t.get('tier', '—')} 级）"],
                 tags=[track, "大赛道仍高效"], periods=periods,
                 why="大赛道通常等于红海，但这个赛道的头部席位占比明显高于供给占比，"
                     "说明需求端还在吸收新作品，堆量没有立刻摊薄单款回报。",
                 action=f"可以做「{track}」，但要靠明确的情境/数值钩子做差异化，"
                        "并持续盯住命中效率是否跌破 1×。")
        elif share <= 0.13 and hit >= 1.15 and sc >= 45 and fit >= 0.6:
            _add(out, kind="opportunity",
                 title=f"「{track}」只用 {supply} 款供给抢到 {top10} 个头部席位，命中 {hit:.2f}×",
                 score=52 + hit * 14 + sc * 0.22,
                 metric=f"{hit:.2f}×", metric_label="头部命中效率",
                 evidence=[f"供给 {supply} 款 / 占比 {_pct(share)}",
                           f"Top10 席位 {top10} 个",
                           f"单款均热 {t.get('yield', 0):.0f}",
                           f"AI 适配度 {fit:.2f}"],
                 tags=[track, "低供给高命中"], periods=periods,
                 why="供给占比明显小于头部席位占比，说明平台愿意给这类题材曝光，"
                     "而竞争者还没堆上来。",
                 action=f"把「{track}」列为优先试水方向，用规则/数值驱动的小体量原型快速验证，"
                        "别一上来就做长线内容。")
        if fit < 0.6 and sc >= 55:
            _add(out, kind="risk",
                 title=f"「{track}」机会分 {sc:.0f}，但 AI 制造适配度只有 {fit:.2f}",
                 score=56 + (0.6 - fit) * 60,
                 metric=f"{fit:.2f}", metric_label="AI 适配度",
                 evidence=[f"机会分 {sc:.0f}（{t.get('tier', '—')} 级）",
                           f"AI 制造适配度 {fit:.2f}",
                           f"命中效率 {hit:.2f}×"],
                 tags=[track, "实现风险"], periods=periods,
                 why="赛道分衡量的是流量机会，不等于「适合你做」。这类题材往往依赖"
                     "长线美术一致性、实时联机或复杂 3D 物理，正是 AI 生成最容易翻车的地方。",
                 action="只借鉴它的题材钩子（标题、数值成长感），不要照搬完整玩法形态。")


# ---------------------------------------------------------------------------
# 2. 多期一致性：哪些结论不是单日噪声
# ---------------------------------------------------------------------------

def _stable_leaders(out: list[dict], days: dict[str, dict]) -> None:
    full = [(k, d) for k, d in sorted(days.items())
            if d.get("complete") and d.get("tracks")]
    if len(full) < 2:
        return
    top_counts: dict[str, int] = defaultdict(int)
    for _, d in full:
        for t in d["tracks"][:3]:
            top_counts[t["track"]] += 1
    stable = [x for x, n in top_counts.items() if n >= 2]
    if not stable:
        return
    names = "、".join(f"「{x}」" for x in stable[:3])
    _add(out, kind="structure",
         title=f"{names} 在 {len(full)} 个完整统计日都稳居机会分前三",
         score=78 + len(stable) * 4,
         metric=f"{len(full)}/{len(full)}", metric_label="稳定入榜",
         evidence=[f"含热度的完整统计日 {len(full)} 天：{', '.join(k for k, _ in full)}"] +
                  [f"{x} 入榜 {n} 次" for x, n in sorted(top_counts.items(), key=lambda kv: -kv[1])[:4]],
         tags=stable[:3] + ["多期一致"], periods=[k for k, _ in full],
         why="单日峰值极易被一款爆款带偏；能在多个统计日重复进入前三，"
             "才说明是平台口味的结构性偏好而不是运气。",
         action="选品时优先从这几个赛道里找切口；单日冒头但只出现一次的题材先记下来观察。")


# ---------------------------------------------------------------------------
# 3. 跨期机会分变化与品类迁移
# ---------------------------------------------------------------------------

def _movements(out: list[dict], days: dict[str, dict], weeks: dict[str, dict]) -> None:
    full = [(k, d) for k, d in sorted(days.items()) if d.get("complete") and d.get("tracks")]
    if len(full) >= 2:
        first, last = full[0], full[-1]
        fmap = {t["track"]: t["score"] for t in first[1]["tracks"]}
        lmap = {t["track"]: t["score"] for t in last[1]["tracks"]}
        deltas = [(k, lmap[k] - fmap[k], fmap[k], lmap[k])
                  for k in lmap if k in fmap and abs(lmap[k] - fmap[k]) >= 4]
        for track, diff, a, b in sorted(deltas, key=lambda x: -abs(x[1]))[:2]:
            _add(out, kind="trend",
                 title=f"「{track}」机会分从 {a:.0f} 变到 {b:.0f}（{diff:+.0f}）",
                 score=54 + min(abs(diff), 30),
                 metric=f"{diff:+.0f}", metric_label="机会分变化",
                 evidence=[f"{first[0]}：{a:.0f} 分", f"{last[0]}：{b:.0f} 分",
                           "口径：单日全量样本，非累计"],
                 tags=[track, "分数迁移"], periods=[first[0], last[0]],
                 why="机会分由单位供给回报、头部命中效率等分项加权而成，"
                     "分数移动通常来自供给结构变化，而不是玩家突然变心。",
                 action="上升趋势就小步加码；下降趋势先查是不是供给突然变拥挤，别急着否定题材。")

    # 标签供给的累计迁移（用周报的 category_delta 汇总）
    acc: dict[str, int] = defaultdict(int)
    wkeys = []
    # 平台标签不是玩法品类：不同数据源的标签口径差异会制造假的「升温」
    platform_tags = ("TapTap制造", "制造", "暂无评分", "高分游戏")
    for wk, w in sorted(weeks.items()):
        wkeys.append(wk)
        for k, v in (w.get("category_delta") or {}).items():
            if any(p in k for p in platform_tags):
                continue
            acc[k] += v.get("delta", 0)
    ups = sorted([(k, v) for k, v in acc.items() if v > 0], key=lambda kv: -kv[1])[:1]
    downs = sorted([(k, v) for k, v in acc.items() if v < 0], key=lambda kv: kv[1])[:1]
    for k, v in ups:
        _add(out, kind="trend",
             title=f"「{k}」供给累计增加 {v:+d} 款，是这段时间最明显的升温标签",
             score=50 + min(v * 2, 20),
             metric=f"{v:+d}", metric_label="供给净变化",
             evidence=[f"覆盖 {len(wkeys)} 个 ISO 周", "口径：主标签分布，一件作品只计一次"],
             tags=[k, "供给升温"], periods=wkeys,
             why="标签供给升温往往先于拥挤：早期还有窗口，堆到一定量后头部命中效率会掉下来。",
             action="现在切进去还有位置，但必须带差异化钩子；同时盯住命中效率是否开始低于 1×。")
    for k, v in downs:
        _add(out, kind="trend",
             title=f"「{k}」供给累计减少 {v:+d} 款，退潮未必是坏消息",
             score=48 + min(-v * 2, 18),
             metric=f"{v:+d}", metric_label="供给净变化",
             evidence=[f"覆盖 {len(wkeys)} 个 ISO 周", "口径：主标签分布"],
             tags=[k, "供给退潮"], periods=wkeys,
             why="退潮可能代表平台口味转移，也可能只是竞争者少了；"
                 "要看头部席位和单款均热有没有同步下滑才能判断。",
             action="别单凭供给减少就撤；用一件小成本原型测一下当前的实际曝光再说。")


# ---------------------------------------------------------------------------
# 4. 头部集中度 / 质量-曝光背离 / 占位率 / 数据完整度
# ---------------------------------------------------------------------------

def _structure(out: list[dict], days: dict[str, dict], weeks: dict[str, dict],
               bundle: dict) -> None:
    full = [(k, d) for k, d in sorted(days.items()) if d.get("complete")]
    # 头部集中度
    ratios = []
    for k, d in full:
        st = d.get("stats", {})
        med, peak = st.get("median"), st.get("peak")
        if med and peak:
            ratios.append((k, peak / med, peak, med))
    if ratios:
        k, ratio, peak, med = max(ratios, key=lambda x: x[1])
        _add(out, kind="structure",
             title=f"头部极度集中：{k} 单款峰值 {peak:.0f}，是当日中位的 {ratio:.1f} 倍",
             score=60 + min(ratio, 25),
             metric=f"{ratio:.1f}×", metric_label="峰值/中位",
             evidence=[f"{k}：中位 {med:.0f}、峰值 {peak:.0f}",
                       f"当日收录 {days[k]['stats'].get('new', '—')} 款",
                       "热度是平台曝光量，不是玩家数"],
             tags=["头部集中度", k], periods=[x[0] for x in full],
             why="少数爆款拿走绝大部分曝光，平均值会被拉高；"
                 "拿「均值」判断赛道热度容易高估普通作品的真实回报。",
             action="看赛道用中位数和 Top10 席位，不要用均值；把爆款当异常值而不是目标。")

    # 质量-曝光背离
    buried = [b for w in weeks.values() for b in w.get("buried", [])]
    if buried:
        _add(out, kind="opportunity",
             title=f"发现 {len(buried)} 款「高分低曝」：评分在线却没推开",
             score=58 + min(len(buried) * 2, 16),
             metric=str(len(buried)), metric_label="款",
             evidence=[f"口径：评分 ≥ 8.5 且热度低于同期中位",
                       f"代表：{('、'.join(b['name'] for b in buried[:3])) or '—'}"],
             tags=["标题钩子", "口碑"], periods=[b.get("date", "") for b in buried[:4]],
             why="玩法质量不是唯一瓶颈，题材与标题的第一眼钩子往往决定能不能拿到初始曝光。",
             action="逐条拆它们的标题和题材：把「玩法说明」改成「一眼能懂的情境 + 冲突」。")

    # 占位率 / 开分率
    zeros = [(k, d["stats"].get("zero_rate"), d["stats"].get("open_rate"))
             for k, d in full if d["stats"].get("zero_rate") is not None]
    if len(zeros) >= 2:
        zs = [z for _, z, _ in zeros]
        opens = [o for _, _, o in zeros if o is not None]
        z0, z1 = zs[0], zs[-1]
        o0, o1 = (opens[0], opens[-1]) if len(opens) >= 2 else (None, None)
        if o0 is not None and abs(o1 - o0) >= 0.03:
            title = (f"开分率从 {_pct(o0)} 升到 {_pct(o1)}，但零互动仍占 {_pct(z1)}")
        else:
            title = f"每期约 {_pct(statistics.mean(zs))} 的新品零评论零评分，纯占位没改善"
        _add(out, kind="structure",
             title=title,
             score=64 + abs((o1 or 0) - (o0 or 0)) * 60,
             metric=_pct(statistics.mean(zs)), metric_label="纯占位率",
             evidence=[f"{k}：开分 {_pct(o)} / 纯占位 {_pct(z)}" for k, z, o in zeros],
             tags=["真实参与", "上架≠被看见"], periods=[k for k, _, _ in zeros],
             why="上架数量是供给，评分与评论才是参与。大量作品连一次互动都没拿到，"
                 "说明「做出来」和「被看见」之间还隔着一个分发门槛。",
             action="把首屏标题/封面和前 30 秒玩法反馈当成核心功能做，别只堆内容量。")

    # 数据完整度（诚实标注，避免把轻量快照当流量结论）
    total, complete = len(days), len(full)
    if total > complete:
        _add(out, kind="structure",
             title=f"{total} 个统计日里只有 {complete} 天有热度口径，流量结论只看这 {complete} 天",
             score=70,
             metric=f"{complete}/{total}", metric_label="完整快报",
             evidence=[f"完整快报：{', '.join(k for k, _ in full) or '无'}",
                       f"轻量快照 {total - complete} 天：仅含上架/评分/标签",
                       "轻量快照不参与热度类指标与机会分"],
             tags=["数据口径", "缺数据不伪造"], periods=sorted(days),
             why="日历、榜单、标签页快照没有平台热度字段，把它们混进热度统计会得出假趋势。",
             action="热度/机会分类结论以完整快报为准；轻量快照只用来看标签迁移和评分分布。")


# ---------------------------------------------------------------------------
# 5. 赛道机会榜（编号行，给首页和侧栏用）
# ---------------------------------------------------------------------------

def _track_rows(overall: list[dict], bundle: dict) -> list[dict]:
    directions = {}
    for w in bundle.get("weeks", {}).values():
        for d in w.get("directions", []):
            directions.setdefault(d.get("track"), d.get("title"))
    rows = []
    for i, t in enumerate(overall, 1):
        hit, fit, sc = t.get("hit_efficiency", 0), t.get("maker_fit", 0.5), t.get("score", 0)
        share = t.get("share", 0)
        if hit < 0.95:
            # 命中不足有两种成因：堆量摊薄（供给占比高）与需求端没接住
            # （供给本来就少）。不区分会把「9 款供给」也说成拥挤，误导选品。
            if share >= 0.15:
                verdict, tone = "供给拥挤、头部命中不足，别做泛品类", "red"
            else:
                verdict, tone = "供给不多但头部回报差，先观察别急着做", "amber"
        elif fit < 0.6:
            verdict, tone = "分数靠早期曝光撑起，AI 实现风险高", "amber"
        elif hit >= 1.15 and sc >= 55:
            verdict, tone = "少量供给抢到更多头部，值得优先试水", "green"
        else:
            verdict, tone = "表现居中，适合小成本验证", "blue"
        rows.append({
            "rank": i, "track": t["track"], "score": round(sc, 1), "tier": t.get("tier", "—"),
            "supply": t.get("supply", 0), "share": round(t.get("share", 0) * 100, 1),
            "yield": round(t.get("yield", 0)), "hit": round(hit, 2),
            "fit": round(fit, 2), "verdict": verdict, "tone": tone,
            "direction": directions.get(t["track"], ""),
            "evidence": t.get("evidence", ""),
        })
    return rows


# ---------------------------------------------------------------------------
# 6. 每期一句话（日报/周报页顶部，取代原来一串信号）
# ---------------------------------------------------------------------------

def _day_brief(k: str, d: dict) -> str:
    st, tracks = d.get("stats", {}), d.get("tracks", [])
    if st.get("heat_days"):
        lead = (f"「{tracks[0]['track']}」{tracks[0]['score']:.0f} 分" if tracks else "样本不足，未算机会分")
        cmap = d.get("category_map", {})
        biggest = max(cmap, key=cmap.get) if cmap else None
        tail = f"「{biggest}」供给最多（{cmap[biggest]} 款），但要看头部席位落在哪" if biggest else ""
        return (f"{st.get('new', '—')} 款新品，热度中位 {st.get('median', '—')}、峰值 {st.get('peak', '—')}；"
                f"机会分最高 {lead}。{tail}。")
    return (f"轻量快照：收录 {d.get('count', 0)} 条，无热度口径；"
            f"开分率 {_pct(st.get('open_rate'))}、纯占位 {_pct(st.get('zero_rate'))}。"
            "本期只用来看标签迁移与评分，不参与流量类结论。")


def _week_brief(w: dict) -> str:
    s, tracks = w.get("summary", {}), w.get("tracks", [])
    lead = ("机会分前三 " + "、".join(f"{t['track']} {t['score']:.0f}" for t in tracks[:3])
            if tracks else "机会分暂缺（热度样本不足），方向为经验估值")
    rising = "、".join(k for k, _ in w.get("rising", [])[:2]
                      if "TapTap制造" not in k) or "无"
    return (f"覆盖 {s.get('days', '—')}/7 天、{s.get('total_records', '—')} 条记录，完整度 {_pct(w.get('coverage'))}；"
            f"{lead}；供给升温 {rising}。")


# ---------------------------------------------------------------------------
# 7. 一句话总判断（纯文本，供 JSON 接口 / CLI / 首页共用）
# ---------------------------------------------------------------------------

def _headline(rows: list[dict], meta: dict) -> str:
    # 推荐赛道要同时满足「命中效率高」与「AI 做得出来」，避免把高波动、
    # 低适配度的修仙类题材（分数靠早期曝光撑起）当成主攻方向。
    good = [r["track"] for r in rows if r["hit"] >= 1.2 and r["fit"] >= 0.6][:2]
    # 「避开堆量」要挑供给最多且命中不足的赛道，与风险规律的证据口径一致，
    # 否则会出现「只有 9 款供给却被说成泛品类堆量」这种自相矛盾的结论。
    low = [r for r in rows if r["hit"] < 1.0]
    worst = max(low, key=lambda r: r["supply"]) if low else None
    parts = []
    if good:
        parts.append(f"优先试水「{'、'.join(good)}」这类头部命中大于 1× 的赛道"
                     "（用更少供给抢到更多曝光）")
    if worst:
        parts.append(f"避开在「{worst['track']}」做泛品类堆量"
                     f"（{worst['supply']} 款供给只换来 {worst['hit']:.2f}× 头部命中）")
    parts.append(f"{meta['days']} 个统计日里只有 {meta['complete_days']} 天含热度口径，"
                 "流量类结论以这几天为准")
    return "；".join(parts) + "。"


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def build_insights(bundle: dict, base: dict | None = None) -> dict:
    days, weeks = bundle.get("days", {}), bundle.get("weeks", {})
    overall = bundle.get("overall_tracks", [])
    full_periods = [k for k, d in sorted(days.items()) if d.get("complete")]

    items: list[dict] = []
    _yield_gap(items, overall, full_periods or sorted(days))
    _stable_leaders(items, days)
    _movements(items, days, weeks)
    _structure(items, days, weeks, bundle)

    # 去重 + 按显著度排序 + 每类配额，保证首页结论多样
    seen, uniq = set(), []
    for it in sorted(items, key=lambda x: -x["score"]):
        if it["title"] in seen:
            continue
        seen.add(it["title"])
        uniq.append(it)
    picked, per_kind = [], defaultdict(int)
    for it in uniq:
        if per_kind[it["kind"]] >= PER_KIND:
            continue
        picked.append(it)
        per_kind[it["kind"]] += 1
        if len(picked) >= MAX_ITEMS:
            break
    rows = _track_rows(overall, bundle)
    vgames = CS.load_verified()
    for i, it in enumerate(picked, 1):
        it["rank"] = i
        it["confidence_note"] = _confidence_note(it["confidence"])
        # 每条规律都必须挂至少 1 个已核实的具体作品，建议不能空口无凭
        prefer = ""
        for t in (it.get("tags") or []):
            ts = str(t)
            if any(ts == r["track"] or ts in r["track"] or r["track"] in ts for r in rows):
                prefer = ts
                break
        it["examples"] = CS.examples_for(vgames, rows, prefer=prefer, limit=2)

    meta = {
        "total": len(picked),
        "days": len(days), "weeks": len(weeks),
        "complete_days": len(full_periods),
        "tracks": len(overall),
        "generated_at": bundle.get("generated_at"),
    }
    return {
        "items": picked,
        "by_kind": {k: [x for x in picked if x["kind"] == k] for k in KINDS},
        "kinds": KINDS,
        "track_rows": rows,
        "headline": _headline(rows, meta),
        "headline_examples": CS.examples_for(vgames, rows, limit=2),
        "day_briefs": {k: _day_brief(k, d) for k, d in days.items()},
        "week_briefs": {k: _week_brief(w) for k, w in weeks.items()},
        "meta": meta,
    }
