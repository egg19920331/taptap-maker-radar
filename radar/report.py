# -*- coding: utf-8 -*-
"""报告层：生成单文件、离线可打开的 HTML 交互报告（无外部 CDN 依赖）。"""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

from .config import COMPLIANCE, MAKER_FIT_NOTE, WEIGHTS

ACCENT = "#0fb9a6"
ACCENT2 = "#4c6fff"
WARN = "#e8833a"
RED = "#e05252"
GREEN = "#18a058"

TIER_COLOR = {"S": ACCENT, "A": ACCENT2, "B": "#8a8f98", "C": "#b9bec6"}


def e(s) -> str:
    return html.escape(str(s), quote=True)


def pct(x: float) -> str:
    return f"{x * 100:.0f}%"


# ---------------------------------------------------------------------------
# 图表（内联 SVG）
# ---------------------------------------------------------------------------

def score_bars(tracks: list[dict]) -> str:
    rows = []
    W, H = 720, 44
    for i, t in enumerate(tracks):
        y = i * H + 8
        w = 430 * (t["score"] / 100)
        color = TIER_COLOR.get(t["tier"], "#999")
        rows.append(f"""
        <text x="0" y="{y + 19}" class="lbl">{e(t['track'])}</text>
        <rect x="112" y="{y + 6}" width="430" height="18" rx="9" fill="#eef1f4"/>
        <rect x="112" y="{y + 6}" width="{w:.1f}" height="18" rx="9" fill="{color}" opacity="0.88"/>
        <text x="552" y="{y + 20}" class="val">{t['score']:.1f}</text>
        <text x="604" y="{y + 20}" class="tag" fill="{color}">{t['tier']} 级</text>""")
    return f'<svg viewBox="0 0 720 {len(tracks) * H + 16}" class="chart">' + "".join(rows) + "</svg>"


def scatter(matrix: list[dict]) -> str:
    if not matrix:
        return ""
    W, H, PAD = 720, 420, 62
    xs = [m["x"] for m in matrix]
    ys = [m["y"] for m in matrix]
    xmax = max(xs + [1]) * 1.28
    ymax = max(ys + [1]) * 1.25
    def px(v): return PAD + (v / xmax) * (W - PAD - 34)
    def py(v): return H - PAD - (v / ymax) * (H - PAD - 44)
    parts = [
        f'<text x="{W-34}" y="{H-PAD+22}" class="axis" text-anchor="end">供给占比 % → 越右越拥挤</text>',
        f'<text x="{PAD}" y="18" class="axis">↑ 单位供给热度（每款平均分到的曝光）</text>',
    ]
    # 网格 + 刻度
    for gv in (0, 50, 100, 150):
        if gv > ymax:
            continue
        gy = py(gv)
        parts.append(f'<line x1="{PAD}" y1="{gy:.1f}" x2="{W-34}" y2="{gy:.1f}" stroke="#eef1f4"/>')
        parts.append(f'<text x="{PAD-8}" y="{gy+4:.1f}" class="axis" text-anchor="end">{gv}</text>')
    parts.append(f'<line x1="{PAD}" y1="{H-PAD}" x2="{W-34}" y2="{H-PAD}" stroke="#d8dee6"/>')
    parts.append(f'<line x1="{PAD}" y1="28" x2="{PAD}" y2="{H-PAD}" stroke="#d8dee6"/>')
    avg = sum(ys) / len(ys)
    parts.append(f'<line x1="{PAD}" y1="{py(avg):.1f}" x2="{W-34}" y2="{py(avg):.1f}" stroke="#c9d1db" stroke-dasharray="5 5"/>')
    parts.append(f'<text x="{W-38}" y="{py(avg)-7:.1f}" class="axis" text-anchor="end">均值 {avg:.0f}</text>')

    # 气泡内只放编号，名称与分数移到图下的图例，彻底避免标签互相压叠
    for idx, m in enumerate(matrix, 1):
        x, y = px(m["x"]), py(m["y"])
        c = TIER_COLOR.get(m["tier"], "#999")
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{max(11, m["r"])}" '
                     f'fill="{c}" opacity="0.88" stroke="#fff" stroke-width="2"/>')
        parts.append(f'<text x="{x:.1f}" y="{y+4:.1f}" class="dotnum" text-anchor="middle">{idx}</text>')
    return f'<svg viewBox="0 0 {W} {H}" class="chart">' + "".join(parts) + "</svg>"


def scatter_legend(matrix: list[dict]) -> str:
    items = []
    for idx, m in enumerate(matrix, 1):
        c = TIER_COLOR.get(m["tier"], "#999")
        items.append(
            f'<span class="lg"><i style="background:{c}">{idx}</i>'
            f'{e(m["track"])} <b>{m["score"]:.0f}</b></span>')
    return '<div class="legend">' + "".join(items) + "</div>"


def trend_chart(daily_stats: list[dict]) -> str:
    if not daily_stats:
        return ""
    W, H, PAD = 720, 250, 48
    n = len(daily_stats)
    step = (W - PAD - 30) / max(n, 1)
    newmax = max([d["new"] for d in daily_stats] + [1]) * 1.3
    heatmax = max([d["median"] for d in daily_stats] + [1]) * 1.3
    parts = [f'<line x1="{PAD}" y1="{H-PAD}" x2="{W-30}" y2="{H-PAD}" stroke="#d8dee6"/>']
    pts = []
    for i, d in enumerate(daily_stats):
        x = PAD + step * (i + 0.5)
        bh = (d["new"] / newmax) * (H - PAD - 30)
        parts.append(f'<rect x="{x-22:.1f}" y="{H-PAD-bh:.1f}" width="44" height="{bh:.1f}" rx="5" fill="{ACCENT}" opacity="0.20"/>')
        parts.append(f'<text x="{x:.1f}" y="{H-PAD-bh+17:.1f}" class="axis" text-anchor="middle">{d["new"]} 款</text>')
        parts.append(f'<text x="{x:.1f}" y="{H-PAD+20:.1f}" class="axis" text-anchor="middle">{e(d["date"])}</text>')
        y = H - PAD - (d["median"] / heatmax) * (H - PAD - 30)
        pts.append((x, y, d))
    if len(pts) > 1:
        poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
        parts.append(f'<polyline points="{poly}" fill="none" stroke="{ACCENT2}" stroke-width="2.4"/>')
    for x, y, d in pts:
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{ACCENT2}"/>')
        parts.append(f'<text x="{x:.1f}" y="{y-11:.1f}" class="dot" text-anchor="middle">中位 {d["median"]:.0f}</text>')
        parts.append(f'<text x="{x:.1f}" y="{H-PAD+38:.1f}" class="axis" text-anchor="middle">开分 {pct(d["open_rate"])} · 零互动 {pct(d["zero_rate"])}</text>')
    return f'<svg viewBox="0 0 {W} {H+14}" class="chart">' + "".join(parts) + "</svg>"


# ---------------------------------------------------------------------------
# 组件
# ---------------------------------------------------------------------------

def flag_html(flags: list[dict], empty: str = '<span class="muted">—</span>') -> str:
    if not flags:
        return empty
    cmap = {"red": RED, "green": GREEN, "amber": WARN}
    return "".join(
        f'<span class="flag" style="--fc:{cmap.get(f["type"], "#888")}">{e(f["text"])}</span>'
        for f in flags
    )


def track_table(tracks: list[dict]) -> str:
    rows = []
    for i, t in enumerate(tracks, 1):
        c = TIER_COLOR.get(t["tier"], "#999")
        rows.append(f"""
        <tr>
          <td class="rank">{i}</td>
          <td><b>{e(t['track'])}</b><div class="sub">AI 适配 {t['maker_fit']:.2f}</div></td>
          <td class="num"><span class="score" style="color:{c}">{t['score']:.1f}</span><span class="tier" style="background:{c}">{t['tier']}</span></td>
          <td class="num">{t['supply']} <span class="sub">({pct(t['share'])})</span></td>
          <td class="num">{t['yield']:.0f}</td>
          <td class="num">{t['hit_efficiency']:.2f}×</td>
          <td class="num">{t['rating_mean']:.2f} <span class="sub">/ 开分 {pct(t['rating_coverage'])}</span></td>
          <td>{flag_html(t['flags'])}</td>
        </tr>""")
    return "".join(rows)


def category_map_table(maps: list[dict]) -> str:
    if len(maps) < 2:
        return ""
    first, second = maps[0], maps[-1]
    keys = list(first["map"].keys())
    for k in second["map"]:
        if k not in keys:
            keys.append(k)
    rows = []
    for k in keys:
        a, b = first["map"].get(k, 0), second["map"].get(k, 0)
        delta = b - a
        color = GREEN if delta < 0 else (WARN if delta > 0 else "#8a8f98")
        rows.append(f"<tr><td><b>{e(k)}</b></td><td class='num'>{a}</td>"
                   f"<td class='num'>{b}</td>"
                   f"<td class='num' style='color:{color}'>{delta:+d}</td></tr>")
    return ("<table><thead><tr><th>标签</th>"
            f"<th class='num'>{e(first['date'])}</th><th class='num'>{e(second['date'])}</th>"
            "<th class='num'>变化</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")


def direction_cards(directions: list[dict], limit: int = 7) -> str:
    cards = []
    for i, d in enumerate(directions[:limit], 1):
        bms = "".join(f'<li>{e(b)}</li>' for b in d.get("benchmarks", []))
        est = (f'<span class="pill" style="background:#fff3e6;color:#a05a1e">经验估值 · 数据缺口</span>'
               if d.get("estimated") else "")
        cards.append(f"""
        <article class="dir-card">
          <div class="dir-head">
            <div class="dir-no">{i:02d}</div>
            <div>
              <h3>{e(d['title'])}</h3>
              <div class="dir-meta">
                <span class="pill">{e(d['track'])}</span>
                <span class="pill">机会分 {d['track_score']:.1f}</span>
                <span class="pill">{e(d['tier'])} 级</span>{est}
                <span class="pill">开发量 {e(d['effort'])}</span>
                <span class="pill">{e(d['cycle'])}</span>
              </div>
            </div>
          </div>
          <p class="hook"><b>切入点：</b>{e(d['hook'])}</p>
          <p><b>玩法骨架：</b>{e(d['skeleton'])}</p>
          <p class="why"><b>数据依据：</b>{e(d['why'])}</p>
          <p class="basis">{e(d['data_basis'])}</p>
          <div class="dir-flags">{flag_html(d.get('flags', []), empty='')}</div>
          <div class="dir-cols">
            <div><h4>真实对标作品</h4><ul>{bms}</ul></div>
            <div><h4>避坑</h4><p class="pit">{e(d['pitfall'])}</p></div>
          </div>
        </article>""")
    return "".join(cards)


def benchmark_table(benchmarks: list[dict]) -> str:
    rows = []
    for b in benchmarks:
        rows.append(f"""
        <tr>
          <td><b>{e(b.get('name',''))}</b></td>
          <td>{e(b.get('date',''))}</td>
          <td class="num">{e(b.get('rating','—'))}</td>
          <td class="num">{e(b.get('heat','—'))}</td>
          <td>{e(b.get('tags',''))}</td>
          <td>{e(b.get('note',''))}</td>
        </tr>""")
    return "".join(rows)


# ---------------------------------------------------------------------------
# 主模板
# ---------------------------------------------------------------------------

def build_html(analysis: dict, snapshot_meta: list[dict]) -> str:
    s = analysis["summary"]
    tracks = analysis["tracks"]
    top = tracks[0] if tracks else {}
    second = tracks[1] if len(tracks) > 1 else {}
    red = [t for t in tracks if any(f["type"] == "red" for f in t["flags"])]
    blue = [t for t in tracks if any("低供给高命中" in f["text"] for f in t["flags"])]

    conclusions = [
        f"当前样本里机会分最高的是「<b>{e(top.get('track','—'))}</b>」（{top.get('score',0):.1f} 分，{top.get('tier','—')} 级），"
        f"单位供给热度 {top.get('yield',0):.0f}、头部命中效率 {top.get('hit_efficiency',0):.2f}×。",
        f"制造频道冷启动是常态：样本平均开分率约 <b>{pct(s['open_rate_avg'])}</b>、"
        f"零评论零评分的「纯占位」约 <b>{pct(s['zero_rate_avg'])}</b>。"
        "所以选品要优先找「少量供给就能抢到头部」的赛道，而不是跟着供给量走。",
        (f"「{e('、'.join(t['track'] for t in red))}」被标记为堆量红海：供给占比高、头部命中效率却低于 1。"
         if red else "本期未发现明显的堆量红海赛道。"),
        (f"「{e('、'.join(t['track'] for t in blue))}」属于低供给高命中窗口，是最值得优先试水的方向。"
         if blue else "建议结合机会矩阵左上方（低供给、高单款回报）的赛道优先试水。"),
        "赛道分衡量的是「流量机会」，不等于「适合你做」：角色扮演修仙虽为 A 级，但热度集中在较早统计日、近期零头部且 AI 适配度仅 0.55，仍被列入避坑清单。请连同方向卡的开发量与风险标记一起判断。",
        "热度只代表平台曝光量，评分与评论才代表玩家真实参与；两者必须分开读，别被单日峰值误导。",
    ]

    weight_rows = "".join(
        f"<tr><td>{e(k)}</td><td class='num'>{v:.0%}</td><td>{e(desc)}</td></tr>"
        for (k, v), desc in zip(WEIGHTS.items(), [
            "品类总热度 ÷ 供给数量，衡量「每做一款平均能分到多少曝光」",
            "Top10 席位占比 ÷ 供给占比，>1 表示以少量供给抢到更多头部",
            "品类累计热度与平均热度，衡量需求体量",
            "1 − 供给占比，越不拥挤越容易冒头",
            "开分率、平均评分、评论数，衡量玩家真实参与",
            "玩法能否被 AI 稳定生成（规则/数值/文本驱动得分高）",
        ])
    )

    meta_rows = "".join(
        f"<tr><td>{e(m.get('file',''))}</td><td>{e(m.get('date',''))}</td>"
        f"<td class='num'>{m.get('count',0)}</td><td class='url'>{e(m.get('url',''))}</td></tr>"
        for m in snapshot_meta
    )

    avoid_html = "".join(
        f"<li><b>{e(a['title'])}</b><p>{e(a['reason'])}</p></li>" for a in analysis["avoid"]
    )
    signals_html = "".join(f"<li>{e(x)}</li>" for x in analysis.get("signals", []))
    map_table = category_map_table(analysis.get("category_maps", []))

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>TapTap 制造 · 选品机会雷达</title>
<style>
:root {{
  --accent:{ACCENT}; --accent2:{ACCENT2}; --warn:{WARN}; --red:{RED}; --green:{GREEN};
  --bg:#f6f8fa; --card:#fff; --ink:#1c2430; --sub:#6b7684; --line:#e5eaf0;
}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);
  font:15px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;}}
.wrap{{max-width:1080px;margin:0 auto;padding:0 24px 80px}}
header{{background:linear-gradient(135deg,#0d2b3e 0%,#124b52 55%,#0fb9a6 100%);color:#fff;padding:52px 0 44px;margin-bottom:28px}}
header .wrap{{padding-bottom:0}}
.kicker{{font-size:12px;letter-spacing:.22em;text-transform:uppercase;opacity:.72;margin-bottom:12px}}
h1{{font-size:34px;line-height:1.3;margin:0 0 12px;font-weight:700}}
header p{{margin:0;opacity:.88;max-width:760px}}
.badges{{margin-top:20px;display:flex;gap:9px;flex-wrap:wrap}}
.badge{{background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.22);
  padding:5px 12px;border-radius:20px;font-size:12px}}
section{{background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:26px 28px;margin-bottom:22px;box-shadow:0 2px 10px rgba(20,40,60,.03)}}
h2{{font-size:20px;margin:0 0 6px;display:flex;align-items:center;gap:10px}}
h2::before{{content:"";width:4px;height:20px;border-radius:3px;background:var(--accent)}}
h3{{font-size:17px;margin:0 0 6px}}
h4{{font-size:13px;color:var(--sub);margin:0 0 8px;letter-spacing:.04em}}
.lead{{color:var(--sub);margin:0 0 18px;font-size:13px}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:18px 0 4px}}
.kpi{{background:#f8fafb;border:1px solid var(--line);border-radius:10px;padding:14px 16px}}
.kpi .v{{font-size:26px;font-weight:700;color:var(--accent);line-height:1.2}}
.kpi .l{{font-size:12px;color:var(--sub);margin-top:4px}}
ul.concl{{margin:0;padding-left:20px}}
ul.concl li{{margin:9px 0}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--sub);font-weight:600;font-size:12px;
  border-bottom:1px solid var(--line);padding:10px 8px;white-space:nowrap}}
td{{padding:11px 8px;border-bottom:1px solid #f0f3f6;vertical-align:top}}
tr:last-child td{{border-bottom:none}}
td.num{{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}}
.rank{{color:var(--sub);width:28px}}
.score{{font-size:18px;font-weight:700}}
.tier{{color:#fff;border-radius:5px;padding:1px 7px;font-size:11px;margin-left:6px}}
.sub{{color:var(--sub);font-size:11px}}
.chart{{width:100%;height:auto;display:block;margin-top:8px}}
.chart .lbl{{font-size:13px;fill:#1c2430}}
.chart .val{{font-size:13px;fill:#1c2430;font-weight:700}}
.chart .tag{{font-size:12px;font-weight:700}}
.chart .axis{{font-size:11px;fill:#8b96a3}}
.chart .dot{{font-size:11px;fill:#3b4654;font-weight:600}}
.chart .dotscore{{font-size:10px;fill:#fff;font-weight:700}}
.chart .dotlabel{{font-size:12px;font-weight:700;paint-order:stroke;stroke-linejoin:round}}
.chart .dotnum{{font-size:12px;fill:#fff;font-weight:800}}
.legend{{display:flex;flex-wrap:wrap;gap:8px 16px;margin-top:14px;padding-top:14px;border-top:1px dashed var(--line)}}
.lg{{font-size:12.5px;color:#3c4654;display:inline-flex;align-items:center;gap:6px}}
.lg i{{width:20px;height:20px;border-radius:50%;color:#fff;font-style:normal;font-size:11px;
  font-weight:800;display:inline-flex;align-items:center;justify-content:center}}
.lg b{{color:var(--accent)}}
.flag{{display:inline-block;font-size:11px;line-height:1.5;padding:2px 8px;margin:2px 4px 2px 0;
  border-radius:5px;color:var(--fc);background:color-mix(in srgb,var(--fc) 10%,#fff);
  border:1px solid color-mix(in srgb,var(--fc) 28%,#fff)}}
.muted{{color:#aab2bd;font-size:12px}}
.dir-card{{border:1px solid var(--line);border-radius:12px;padding:20px;margin:16px 0;background:#fcfdfe}}
.dir-head{{display:flex;gap:14px;align-items:flex-start;margin-bottom:12px}}
.dir-no{{font-size:26px;font-weight:800;color:var(--accent);opacity:.35;line-height:1}}
.dir-meta{{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}}
.pill{{font-size:11px;background:#eef4f5;color:#3c6b6b;border-radius:20px;padding:2px 9px}}
.dir-card p{{margin:7px 0;font-size:13.5px}}
.hook{{background:#f0faf8;border-left:3px solid var(--accent);padding:9px 12px;border-radius:0 6px 6px 0}}
.why{{color:#2c3a48}}
.basis{{font-size:12px;color:var(--sub);background:#f6f8fa;padding:8px 11px;border-radius:6px}}
.dir-cols{{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:14px}}
.dir-cols ul{{margin:0;padding-left:18px;font-size:12.5px}}
.dir-cols li{{margin:3px 0}}
.pit{{color:#a04a20!important;background:#fff6ef;padding:9px 12px;border-radius:6px}}
.avoid li{{margin:12px 0}}
.avoid p{{margin:3px 0 0;color:var(--sub);font-size:13px}}
.note{{font-size:12.5px;color:var(--sub)}}
code{{background:#eef2f5;padding:2px 6px;border-radius:4px;font-size:12px}}
pre{{background:#101c26;color:#d8e6ec;padding:16px 18px;border-radius:9px;overflow-x:auto;
  font-size:12px;line-height:1.7}}
.url{{word-break:break-all;font-size:11px;color:var(--sub)}}
footer{{text-align:center;color:var(--sub);font-size:12px;padding:20px 0}}
@media(max-width:720px){{.dir-cols{{grid-template-columns:1fr}} h1{{font-size:26px}} section{{padding:20px}}}}
</style>
</head>
<body>
<header><div class="wrap">
  <div class="kicker">TapTap Maker · Opportunity Radar</div>
  <h1>TapTap 制造 · 小游戏选品机会雷达</h1>
  <p>基于 TapTap 公开榜单、TapTap制造标签页、游戏日历与制造频道每日快报，量化「哪类小游戏更容易拿到流量」，并给出可直接交给 AI 制造的开发方向。</p>
  <div class="badges">
    <span class="badge">生成时间 {datetime.now().strftime('%Y-%m-%d %H:%M')}</span>
    <span class="badge">样本 {s['sample_total']} 条</span>
    <span class="badge">覆盖 {len(s['dates'])} 个统计日</span>
    <span class="badge">{s['source_count']} 类数据源</span>
    <span class="badge">离线单文件报告</span>
  </div>
</div></header>

<div class="wrap">

<section>
  <h2>一句话结论</h2>
  <p class="lead">先看结论，再看数据。所有判断都可以下拉到下方表格逐项核对。</p>
  <ul class="concl">{''.join(f'<li>{c}</li>' for c in conclusions)}</ul>
  <div class="cards">
    <div class="kpi"><div class="v">{s['sample_total']}</div><div class="l">标准样本记录</div></div>
    <div class="kpi"><div class="v">{s['daily_sample']}</div><div class="l">含热度的新品样本</div></div>
    <div class="kpi"><div class="v">{s['track_count']}</div><div class="l">参评赛道</div></div>
    <div class="kpi"><div class="v">{pct(s['open_rate_avg'])}</div><div class="l">平均开分率</div></div>
    <div class="kpi"><div class="v">{pct(s['zero_rate_avg'])}</div><div class="l">零互动「纯占位」</div></div>
  </div>
</section>

<section>
  <h2>品类机会分排行</h2>
  <p class="lead">分数 = 单位供给回报、头部命中效率、需求、蓝海度、真实参与、AI 适配度的加权和（权重见文末）。命中效率 &gt; 1 表示「以更少的供给抢到更多头部席位」。</p>
  {score_bars(tracks)}
  <table>
    <thead><tr><th>#</th><th>赛道</th><th class="num">机会分</th><th class="num">供给</th>
      <th class="num">单款均热</th><th class="num">命中效率</th><th class="num">口碑</th><th>信号</th></tr></thead>
    <tbody>{track_table(tracks)}</tbody>
  </table>
</section>

<section>
  <h2>机会矩阵</h2>
  <p class="lead">横轴＝供给占比（越右越拥挤），纵轴＝单位供给热度（越高越容易分到曝光）。气泡内的编号对应下方图例，图例中数字为机会分。<b>左上区域</b>是理想的「低竞争 / 高回报」窗口。</p>
  {scatter(analysis['matrix'])}
  {scatter_legend(analysis['matrix'])}
</section>

<section>
  <h2>冷启动与趋势</h2>
  <p class="lead">柱＝当日首发数，折线＝热度中位数。制造频道约四成新作零评论零评分，靠堆量很难出头。</p>
  {trend_chart(analysis['daily_stats'])}
  <p class="note">{e(analysis['method']['note'])} 每日口径数据来自制造频道每日快报正文，用于校正样本解析值。</p>
</section>

<section>
  <h2>平台信号与品类迁移</h2>
  <p class="lead">下列内容来自 TapTap 制造每日快报与官方开发者周报原文，是量化模型之外的重要定性依据。两天标签供给的变化，比单日绝对值更能说明口味迁移。</p>
  {map_table}
  <ul class="concl">{signals_html}</ul>
</section>

<section>
  <h2>推荐开发方向</h2>
  <p class="lead">按所属赛道的机会分排序。每条都给出玩法骨架、真实对标作品与避坑点，可以直接改写成给 AI 制造的第一条提示词。</p>
  {direction_cards(analysis['directions'])}
</section>

<section>
  <h2>标杆作品 / 高分低曝清单</h2>
  <p class="lead">这些是抓取到的真实作品，用来给方向提供具象参考。「高分低曝」尤其值得研究：质量在线但没推开，往往意味着题材或标题没踩中分发口味。</p>
  <table>
    <thead><tr><th>作品</th><th>日期</th><th class="num">评分</th><th class="num">热度</th><th>标签</th><th>备注</th></tr></thead>
    <tbody>{benchmark_table(analysis['benchmarks'])}</tbody>
  </table>
</section>

<section>
  <h2>明确不建议的方向</h2>
  <ul class="avoid">{avoid_html}</ul>
</section>

<section>
  <h2>数据来源与合规</h2>
  <p class="note">{e(COMPLIANCE)}</p>
  <table>
    <thead><tr><th>快照文件</th><th>日期</th><th class="num">记录数</th><th>来源 URL</th></tr></thead>
    <tbody>{meta_rows}</tbody>
  </table>
  <p class="note" style="margin-top:14px"><b>关于「接入 TapTap API」：</b>TapTap 官方开放平台（TDS）面向的是游戏内能力（登录、排行榜、云存档、内购等），
  并不提供全站榜单/品类分析接口。本工具的 <code>fetch</code> 走的是浏览器端公开的 <code>webapiv2</code> 榜单接口 + 公开页面解析；
  如你有自有作品并想接入官方运营数据，可在 <code>fetch_tds_self_data()</code> 配置 Client ID / Secret 与对应端点。</p>
</section>

<section>
  <h2>这个工具怎么用</h2>
  <p class="lead">在仓库根目录运行即可，Python 3.9+，依赖 requests / beautifulsoup4。</p>
  <pre># 1) 用内置真实快照，立刻重算并生成报告
python3 run.py all

# 2) 在线抓取最新公开数据（建议在自己的网络环境跑）
python3 run.py refresh --days 7 --proxy http://127.0.0.1:7890

# 3) 只抓数据 / 只解析 / 只分析 / 只出报告，可串成自己的流水线
python3 run.py fetch  --days 7 --out data/live.json
python3 run.py parse  --raw data/raw --out data/snapshot.json
python3 run.py analyze --input data/snapshot.json --out data/analysis.json
python3 run.py report --input data/analysis.json --out report.html

# 4) 导入自己的 CSV（列：name,tags,rating,heat,comments,date,source）
python3 run.py import --file my_games.csv --out data/mine.json</pre>
  <p class="note"><b>日常更新最省事的方式：</b>把最新的「TapTap 制造每日快报」正文另存为
  <code>data/raw/daily_YYYY-MM-DD.txt</code>（首行写 <code>// url: https://www.taptap.cn/moment/xxx</code>），
  然后跑 <code>python3 run.py all</code>，解析器会自动还原连写榜单并纳入统计。</p>
  <p class="note"><b>调判断逻辑：</b>编辑 <code>radar/config.py</code> —— <code>WEIGHTS</code> 改权重、
  <code>TRACK_RULES</code> 改赛道归并、<code>MAKER_FIT</code> 改 AI 适配度、<code>DIRECTIONS</code> 增删候选方向。</p>
</section>

<section>
  <h2>评分模型与口径</h2>
  <p class="lead">{e(analysis['method']['formula'])}</p>
  <table>
    <thead><tr><th>分项</th><th class="num">权重</th><th>含义</th></tr></thead>
    <tbody>{weight_rows}</tbody>
  </table>
  <p class="note" style="margin-top:14px"><b>统计口径：</b>一款作品可同时归属多个赛道（例如「策略 + 模拟经营 + 生存 + 末日」），
  因此各赛道供给占比之和可以大于 100%；需求分项对最近统计日的热度加权 1.5×，让「只在早期出现、近期退潮」的赛道自动降权。
  「开分率」只按每日快报样本计算，「均分」则合并了标签页 / 游戏日历 / 榜单页的评分以提高代表性。</p>
  <p class="note"><b>AI 适配度依据：</b>{e(MAKER_FIT_NOTE)}</p>
  <p class="note"><b>已知局限：</b>① 热度是平台曝光量而非真实玩家数；② 每日快报只覆盖当日首发新品，不含长尾老作品；
  ③ 名称与作者在连写表格中无法 100% 可靠切分，故统计以标签/热度/评分为准，展示用的作品名来自人工核对的标杆清单；
  ④ 每日快报的标签体系不含「文字 / 剧情」类目，该方向以官方周报与聚光灯榜旁证给出经验估值，报告中已单独标注；
  ⑤ 站内接口结构可能变动，工具对失败做了降级处理。建议连续积累 2~4 周数据后再做投入决策。</p>
</section>

<footer>TapTap 制造 · 选品机会雷达 · 仅用于公开数据的辅助决策，不构成收益承诺</footer>
</div>
</body>
</html>"""


def write_report(analysis: dict, snapshot_meta: list[dict], out: str | Path) -> str:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_html(analysis, snapshot_meta), encoding="utf-8")
    return str(path)
