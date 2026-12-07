# -*- coding: utf-8 -*-
"""静态站点生成器 · 高密度情报流。

参考 aihot.news 的信息组织：左侧常驻导航、顶部 chips 筛选与搜索、
紧凑编号榜、按日期分组的日报流，每条内容都是「一句结论 + 数字 + 为什么值得看」。

产出 site/：首页 / 日报 / 周报 / 归档 / 关于 + api/*.json。
纯静态、零外部依赖，可离线归档，也可用任意静态服务器托管。
"""

from __future__ import annotations

import html
import json
from datetime import date
from pathlib import Path

from . import insights as INS
from .config import COMPLIANCE, SCHEDULE, SITE_NAME, SITE_TAGLINE

TONE = {"green": "#0f8f7e", "red": "#b3402a", "blue": "#3b6ea5", "amber": "#a97b2c"}
TIER_COLOR = {"S": "#0f8f7e", "A": "#3b6ea5", "B": "#7a868d", "C": "#a9b0b4"}
WEEKDAY = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def e(x) -> str:
    return html.escape(str(x), quote=True)


def pct(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def num(x) -> str:
    if x is None or x == "":
        return "—"
    if isinstance(x, float):
        return f"{x:g}"
    return str(x)


def dweek(d: str) -> str:
    try:
        return WEEKDAY[date.fromisoformat(d).weekday()]
    except (ValueError, TypeError):
        return ""


# ---------------------------------------------------------------------------
# 样式：浅米白纸面、细线、小字号、高信息密度
# ---------------------------------------------------------------------------

CSS = """
:root{--bg:#faf9f6;--paper:#fff;--ink:#13191c;--ink2:#4a555c;--ink3:#838f95;
 --line:#e6e9e6;--line2:#f0f2ef;--accent:#0f8f7e;--soft:#fbfcfa;
 --green:#0f8f7e;--red:#b3402a;--blue:#3b6ea5;--amber:#a97b2c}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);
 font:13.5px/1.62 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
 -webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}
a:hover{color:var(--accent)}
.mono{font-variant-numeric:tabular-nums;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.muted{color:var(--ink3)}

.side{position:fixed;left:0;top:0;bottom:0;width:198px;background:#fff;
 border-right:1px solid var(--line);padding:17px 11px;overflow-y:auto;z-index:20}
.logo{font-size:16px;font-weight:700;letter-spacing:-.01em;padding:0 9px 13px;
 border-bottom:1px solid var(--line2);margin-bottom:9px;line-height:1.35}
.logo i{display:block;font-style:normal;font-size:10px;letter-spacing:.16em;color:var(--ink3);font-weight:400;margin-top:3px}
.logo b{color:var(--accent)}
.side .group{font-size:10px;color:var(--ink3);letter-spacing:.14em;padding:13px 9px 5px}
.side a.item{display:flex;align-items:center;gap:8px;padding:6px 9px;border-radius:7px;
 color:var(--ink2);font-size:12.5px;margin:1px 0}
.side a.item:hover{background:var(--bg);color:var(--ink)}
.side a.item.on{background:#e9f4f1;color:var(--accent);font-weight:600}
.side .dot{width:6px;height:6px;border-radius:50%;background:var(--line);flex:none}
.side a.item.on .dot{background:var(--accent)}
.side .foot{margin-top:18px;padding:11px 9px 0;border-top:1px solid var(--line2);
 font-size:10.5px;color:var(--ink3);line-height:1.7}

.main{margin-left:198px;min-height:100vh}
.wrap{max-width:1010px;margin:0 auto;padding:0 28px 80px}
.topbar{position:sticky;top:0;background:rgba(250,249,246,.95);backdrop-filter:blur(9px);
 border-bottom:1px solid var(--line);padding:13px 0 11px;z-index:10}
.topbar .wrap{padding-top:0;padding-bottom:0}
h1{font-size:20px;margin:0;font-weight:700;letter-spacing:-.02em;line-height:1.35}
.sub{font-size:11.5px;color:var(--ink3);margin:2px 0 0}
.toolrow{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:11px}
.chip{font-size:11.5px;padding:4px 11px;border-radius:20px;border:1px solid var(--line);
 background:#fff;color:var(--ink2);cursor:pointer;transition:.15s;white-space:nowrap;font-family:inherit}
.chip:hover{border-color:var(--accent);color:var(--accent)}
.chip.on{background:var(--ink);color:#fff;border-color:var(--ink)}
.search{margin-left:auto;border:1px solid var(--line);border-radius:8px;background:#fff;
 padding:5px 10px;font-size:12px;width:215px;color:var(--ink);font-family:inherit}
.search:focus{outline:none;border-color:var(--accent)}
.crumb{font-size:11.5px;color:var(--ink3);padding:13px 0 0}
.crumb a{color:var(--ink2)}

.sec{margin-top:24px}
.sechead{display:flex;align-items:baseline;gap:10px;margin-bottom:8px;
 padding-bottom:7px;border-bottom:1px solid var(--line)}
.sechead h2{font-size:14px;margin:0;font-weight:700;letter-spacing:.01em}
.sechead h2::before{content:"";display:inline-block;width:3px;height:12px;background:var(--accent);
 border-radius:2px;margin-right:8px;vertical-align:-1px}
.sechead .cnt{font-size:11px;color:var(--ink3)}
.sechead .more{margin-left:auto;font-size:11.5px;color:var(--accent)}
.hint{font-size:11.5px;color:var(--ink3);margin:0 0 9px;line-height:1.6}

.lead{background:#fff;border:1px solid var(--line);border-left:3px solid var(--accent);
 border-radius:0 9px 9px 0;padding:14px 18px;font-size:14.5px;line-height:1.72;font-weight:600}
.lead .k{display:block;font-size:10px;letter-spacing:.16em;color:var(--ink3);font-weight:400;margin-bottom:6px}
.lead em{font-style:normal;color:var(--accent)}
.lead .warn{color:var(--red)}

.list{background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden}
.item{border-bottom:1px solid var(--line2)}
.item:last-child{border-bottom:0}
.row{display:flex;align-items:flex-start;gap:10px;padding:10px 14px}
.row.click{cursor:pointer}
.row:hover{background:var(--soft)}
.rank{width:21px;flex:none;text-align:right;color:var(--ink3);font-size:12px;
 font-variant-numeric:tabular-nums;padding-top:2px}
.rank.hot{color:var(--red);font-weight:700}
.rowmain{flex:1;min-width:0}
.ttl{font-size:13.5px;font-weight:600;line-height:1.52}
.tag{display:inline-block;font-size:10px;padding:1px 6px;border-radius:4px;
 margin-left:7px;vertical-align:1px;font-weight:500;white-space:nowrap}
.tag.green{background:#e6f4f0;color:var(--green)}
.tag.red{background:#f8ebe7;color:var(--red)}
.tag.blue{background:#eaf0f8;color:var(--blue)}
.tag.amber{background:#f8f1e2;color:var(--amber)}
.tag.gray{background:#f0f2ef;color:var(--ink3)}
.subline{font-size:11.5px;color:var(--ink3);margin-top:3px;line-height:1.5}
.metric{flex:none;text-align:right;min-width:78px;padding-top:1px}
.metric b{display:block;font-size:14px;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.metric span{font-size:10px;color:var(--ink3)}
.caret{flex:none;color:var(--ink3);font-size:10px;padding-top:4px;width:10px}
.detail{display:none;padding:11px 16px 14px 45px;background:var(--soft);border-top:1px solid var(--line2)}
.row.open+.detail{display:block}
.detail .lbl{font-size:10px;letter-spacing:.12em;color:var(--ink3);margin:9px 0 3px}
.detail .lbl:first-child{margin-top:0}
.detail p{margin:0;font-size:12px;line-height:1.65;color:var(--ink2)}
.detail .act{color:var(--ink);font-weight:600}
.ev{display:flex;gap:5px;flex-wrap:wrap;margin-top:4px}
.ev span{background:#eef1ed;border-radius:4px;padding:2px 7px;font-size:11px;color:var(--ink2)}
.pills{display:flex;gap:5px;flex-wrap:wrap;margin-top:7px}
.pill{font-size:10.5px;background:#f0f2ef;color:var(--ink2);padding:2px 8px;border-radius:20px}

.trow{display:grid;grid-template-columns:22px minmax(120px,1.4fr) minmax(150px,2fr) 74px 70px 62px;
 gap:9px;align-items:center;padding:9px 14px;border-bottom:1px solid var(--line2);font-size:12.5px}
.trow:last-child{border-bottom:0}
.trow.head{background:#fbfcfa;font-size:10.5px;color:var(--ink3);letter-spacing:.06em;font-weight:500}
.tname{font-weight:600}
.tverdict{font-size:11.5px;color:var(--ink2);line-height:1.45}
.bar{height:6px;background:#eef1ed;border-radius:4px;overflow:hidden}
.bar i{display:block;height:100%;border-radius:4px}
.tnum{text-align:right;font-variant-numeric:tabular-nums}

.daygroup{margin-top:14px}
.dayhead{display:flex;align-items:baseline;gap:9px;padding:0 2px 7px;border-bottom:1px solid var(--line)}
.dayhead b{font-size:12.5px}
.dayhead span{font-size:11px;color:var(--ink3)}
.dline{display:flex;gap:12px;padding:11px 2px;border-bottom:1px solid var(--line2)}
.dline:last-child{border-bottom:0}
.dtime{width:88px;flex:none;font-size:11.5px;color:var(--ink3);padding-top:2px}
.dtime b{display:block;color:var(--ink2);font-size:12px}
.dbody{flex:1;min-width:0}
.dbody .t{font-size:13px;font-weight:600;line-height:1.5}
.dbody .s{font-size:12px;color:var(--ink2);line-height:1.6;margin-top:3px}
.nums{display:flex;gap:5px;flex-wrap:wrap;margin-top:7px}
.nums span{font-size:10.5px;background:#eef1ed;color:var(--ink2);padding:2px 7px;border-radius:4px}
.nums span.hot{background:#f8ebe7;color:var(--red)}
.nums span.ok{background:#e6f4f0;color:var(--green)}
.dlink{flex:none;font-size:11.5px;color:var(--accent);padding-top:2px;white-space:nowrap}

table{width:100%;border-collapse:collapse;font-size:12px}
th{text-align:left;font-size:10.5px;color:var(--ink3);letter-spacing:.06em;font-weight:500;
 padding:7px 8px;border-bottom:1px solid var(--line)}
td{padding:8px;border-bottom:1px solid var(--line2);vertical-align:top}
tr:last-child td{border-bottom:0}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.tablebox{background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden}

.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:9px}
.card h3{font-size:13.5px;margin:0 0 5px}
.card p{margin:5px 0;font-size:12px;color:var(--ink2);line-height:1.65}
.card .meta{display:flex;gap:5px;flex-wrap:wrap;margin-bottom:7px}
.card .pit{color:var(--red)}
pre{background:#18272c;color:#d9e6e6;padding:13px 15px;border-radius:9px;overflow-x:auto;
 font-size:11.5px;line-height:1.75;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
code{background:#eef1ed;color:var(--ink);padding:1px 5px;border-radius:4px;font-size:11.5px}
.note{font-size:11.5px;color:var(--ink3);line-height:1.7}
ul.plain{margin:6px 0;padding-left:18px;font-size:12px;color:var(--ink2);line-height:1.75}
ul.plain li{margin:3px 0}
.split{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.pager{display:flex;justify-content:space-between;gap:10px;margin:18px 0 4px;font-size:12px;color:var(--accent)}
.pager span{color:var(--ink3)}
footer{text-align:center;color:var(--ink3);font-size:10.5px;padding:26px 0 0}
.jump{min-height:70vh;display:flex;align-items:center;justify-content:center;padding:30px}
.jump .box{background:#fff;border:1px solid var(--line);border-radius:11px;padding:24px 32px;text-align:center;font-size:13.5px}

.case{background:#fff;border:1px solid var(--line);border-radius:10px;padding:13px 16px;
 margin-bottom:9px;border-left:3px solid var(--green)}
.case.bad{border-left-color:var(--red)}
.case .chead{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.case .chead b{font-size:13.5px}
.case .chead .tag{margin-left:0}
.case .csrc{font-size:11px;color:var(--accent);margin-left:auto;white-space:nowrap}
.case .cmetrics{display:flex;gap:5px;flex-wrap:wrap;margin:8px 0 4px}
.case .cmetrics span{font-size:10.5px;background:#eef1ed;color:var(--ink2);padding:2px 7px;border-radius:4px}
.case .verdict{font-size:12.5px;font-weight:600;margin:5px 0 7px;color:var(--ink)}
.case ol{margin:0;padding-left:18px;font-size:12px;color:var(--ink2);line-height:1.7}
.case ol li{margin:3px 0}
.case .lesson{margin-top:9px;font-size:12px;background:#e9f4f1;color:var(--ink);
 padding:7px 10px;border-radius:6px;line-height:1.6}
.case.bad .lesson{background:#f8ebe7}
.case .clink{font-size:11px;color:var(--ink3);margin-top:8px;line-height:1.55}
.srcrow{display:flex;gap:12px;align-items:flex-start;padding:11px 14px;border-bottom:1px solid var(--line2)}
.srcrow:last-child{border-bottom:0}
.srcrow .sbody{flex:1;min-width:0}
.srcrow .sbody b{font-size:12.5px}
.srcrow .surl{font-size:11px;color:var(--accent);word-break:break-all;display:inline-block;margin-top:2px}
.srcrow .snote{font-size:11.5px;color:var(--ink3);line-height:1.6;margin-top:4px}
.srcrow .scnt{flex:none;font-size:11px;color:var(--ink3);white-space:nowrap;text-align:right;line-height:1.7}
.srcrow .skind{font-size:10px;padding:1px 6px;border-radius:4px;background:#f0f2ef;color:var(--ink3);margin-left:6px}
.exbox{margin:9px 0;padding:9px 11px;background:#f2f6f3;border-radius:7px;border-left:2px solid var(--green)}
.exitem{font-size:11.5px;padding:4px 0;border-bottom:1px dashed var(--line2)}
.exitem:last-child{border-bottom:0}
.exitem b{color:var(--accent);font-weight:600}
.exitem .exm{margin-left:7px;color:var(--ink3);font-size:10.5px}
.exitem .exwhy{color:var(--ink2);line-height:1.6;margin-top:2px}
.exbox .lbl{margin-bottom:6px}

@media(max-width:880px){
 .case .csrc{margin-left:0}
 .srcrow{flex-direction:column;gap:5px}
 .srcrow .scnt{text-align:left}
}
 .side{position:static;width:auto;border-right:0;border-bottom:1px solid var(--line);padding:10px 14px}
 .side .group,.side .foot,.logo i{display:none}
 .logo{border:0;padding:0;margin:0 0 8px}
 .side .items{display:flex;gap:3px;overflow-x:auto}
 .side a.item{white-space:nowrap;padding:5px 9px}
 .main{margin-left:0}
 .wrap{padding:0 15px 55px}
 .trow{grid-template-columns:20px minmax(100px,1.4fr) minmax(100px,1.6fr) 62px}
 .trow .c4,.trow .c5{display:none}
 .split{grid-template-columns:1fr}
 .search{width:100%;margin-left:0}
 .dtime{width:70px}
 .detail{padding-left:16px}
}
"""

JS = """
(function(){
  var q=document.getElementById('q');
  var chips=Array.prototype.slice.call(document.querySelectorAll('[data-filter]'));
  var state={kind:'all',kw:''};
  function visible(el){
    var k=el.getAttribute('data-kind');
    var kindOk=(state.kind==='all'||k===null||k===state.kind);
    var text=(el.getAttribute('data-search')||'').toLowerCase();
    return kindOk&&(!state.kw||text.indexOf(state.kw)>=0);
  }
  function apply(){
    Array.prototype.slice.call(document.querySelectorAll('[data-search]')).forEach(function(el){
      el.style.display=visible(el)?'':'none';
    });
    Array.prototype.slice.call(document.querySelectorAll('[data-group]')).forEach(function(g){
      var rows=Array.prototype.slice.call(g.querySelectorAll('[data-search]'));
      g.style.display=rows.some(function(r){return r.style.display!=='none'})?'':'none';
    });
    Array.prototype.slice.call(document.querySelectorAll('[data-empty]')).forEach(function(el){
      var box=document.getElementById(el.getAttribute('data-empty'));
      if(!box)return;
      var rows=Array.prototype.slice.call(box.querySelectorAll('[data-search]'));
      el.style.display=rows.some(function(r){return r.style.display!=='none'})?'none':'block';
    });
  }
  chips.forEach(function(c){c.addEventListener('click',function(){
    chips.forEach(function(x){x.classList.remove('on')});
    c.classList.add('on'); state.kind=c.getAttribute('data-filter'); apply();
  });});
  if(q){q.addEventListener('input',function(){state.kw=q.value.trim().toLowerCase();apply();});}
  Array.prototype.slice.call(document.querySelectorAll('.row.click')).forEach(function(r){
    r.addEventListener('click',function(){r.classList.toggle('open');});
  });
  apply();
})();
"""


# ---------------------------------------------------------------------------
# 页面骨架
# ---------------------------------------------------------------------------

NAV = [
    ("home", "首页 · 规律", "index.html"),
    ("daily", "每日快报", "daily.html"),
    ("weekly", "每周周报", "weekly.html"),
    ("archive", "全部归档", "archive.html"),
    ("about", "关于 / 口径", "about.html"),
]


def shell(title: str, body: str, active: str = "", prefix: str = "",
          subtitle: str = "", tools: str = "", generated: str = "") -> str:
    nav = []
    for key, label, href in NAV:
        on = " on" if key == active else ""
        nav.append(f'<a class="item{on}" href="{prefix}{href}"><i class="dot"></i>{e(label)}</a>')
    tools_html = f'<div class="toolrow">{tools}</div>' if tools else ""
    top = (f'<div class="topbar"><div class="wrap"><h1>{e(title)}</h1>'
           f'<p class="sub">{e(subtitle)}</p>{tools_html}</div></div>') if title else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{e(title)} · {e(SITE_NAME)}</title>
<link rel="stylesheet" href="{prefix}assets/style.css"/>
</head><body>
<aside class="side"><div class="logo"><b>TapTap 制造</b> · 选品雷达<i>DAILY &amp; WEEKLY RADAR</i></div>
<div class="group">浏览</div><div class="items">{"".join(nav)}</div>
<div class="group">站点</div><div class="items">
<a class="item" href="{prefix}api/latest.json"><i class="dot"></i>JSON 接口</a>
<a class="item" href="{prefix}api/insights.json"><i class="dot"></i>规律数据</a>
<a class="item" href="{prefix}api/search.json"><i class="dot"></i>搜索索引</a>
<a class="item" href="{prefix}archive.html"><i class="dot"></i>历史归档</a></div>
<div class="foot">每日 {e(SCHEDULE['daily_time'])} 快报<br/>周{e(SCHEDULE['weekly_day']+1)} {e(SCHEDULE['weekly_time'])} 周报<br/>
{e(SCHEDULE['timezone'])}<br/>缺数据的日期不会被伪造</div></aside>
<div class="main">{top}<div class="wrap">{body}
<footer>{e(SITE_NAME)} · {e(SITE_TAGLINE)} · 生成于 {e(generated)}</footer>
</div></div>
<script src="{prefix}assets/app.js"></script>
</body></html>"""


def filter_tools() -> str:
    chips = [("all", "全部"), ("opportunity", "机会"), ("risk", "风险"),
             ("trend", "趋势"), ("structure", "结构")]
    out = "".join(
        f'<button class="chip{" on" if k == "all" else ""}" data-filter="{k}">{e(label)}</button>'
        for k, label in chips)
    return out + '<input id="q" class="search" type="search" placeholder="搜索标题、赛道、日期…" />'


def lead_block(kicker: str, text: str) -> str:
    return f'<div class="lead"><span class="k">{e(kicker)}</span>{text}</div>'


def section(head: str, cnt: str, hint: str, inner: str,
            more: tuple[str, str] | None = None, group: bool = False) -> str:
    more_html = f'<a class="more" href="{e(more[1])}">{e(more[0])} →</a>' if more else ""
    attr = ' data-group="1"' if group else ""
    return (f'<section class="sec"{attr}><div class="sechead"><h2>{e(head)}</h2>'
            f'<span class="cnt">{e(cnt)}</span>{more_html}</div>'
            f'<p class="hint">{hint}</p>{inner}</section>')


def empty_hint(box_id: str) -> str:
    return (f'<p class="note" data-empty="{box_id}" style="display:none;padding:14px;text-align:center">'
            '没有匹配的条目，换个关键词或点「全部」。</p>')


# ---------------------------------------------------------------------------
# 组件：规律编号榜 / 赛道榜 / 日报流
# ---------------------------------------------------------------------------

def insight_list(items: list[dict], expanded: int = 1) -> str:
    rows = []
    for it in items:
        tags = "".join(f'<span class="pill">{e(t)}</span>' for t in it["tags"][:4])
        ev = "".join(f'<span>{e(x)}</span>' for x in it["evidence"][:6])
        periods = "、".join(it["periods"][:5]) + ("…" if len(it["periods"]) > 5 else "")
        search = " ".join([it["title"], it["why"], it["action"], " ".join(it["tags"]),
                           " ".join(it["evidence"]), " ".join(it["periods"])]).lower()
        opn = " open" if it["rank"] <= expanded else ""
        color = TONE.get(it["tone"], "#7a868d")
        short_why = it["why"][:76] + ("…" if len(it["why"]) > 76 else "")
        rows.append(f"""<div class="item" data-kind="{e(it['kind'])}" data-search="{e(search)}">
<div class="row click{opn}">
  <div class="rank{" hot" if it['rank'] <= 3 else ''} mono">{it['rank']}</div>
  <div class="rowmain"><div class="ttl">{e(it['title'])}
    <span class="tag {e(it['tone'])}">{e(it['kind_label'])}</span></div>
    <div class="subline">{e(short_why)}</div></div>
  <div class="metric mono"><b style="color:{color}">{e(it['metric'])}</b><span>{e(it['metric_label'])}</span></div>
  <div class="caret">▾</div></div>
<div class="detail">
  <div class="lbl">为什么值得注意</div><p>{e(it['why'])}</p>
  <div class="lbl">该怎么做</div><p class="act">{e(it['action'])}</p>
  {example_chips(it.get('examples', []))}
  <div class="lbl">证据</div><div class="ev">{ev}</div>
  <div class="lbl">依据 · 置信度</div>
  <p>{e(it['span'])}（{e(periods or '全量归档')}） · 置信度 <b>{e(it['confidence'])}</b>：
     {e(it.get('confidence_note', ''))}</p>
  <div class="pills">{tags}</div>
</div></div>""")
    return '<div class="list" id="insight-box">' + "".join(rows) + "</div>" + empty_hint("insight-box")


def track_list(rows: list[dict]) -> str:
    head = ('<div class="trow head"><span>#</span><span>赛道</span><span>一句话判断</span>'
            '<span class="tnum">机会分</span><span class="tnum">命中效率</span>'
            '<span class="tnum">供给</span></div>')
    out = []
    for r in rows:
        color = TIER_COLOR.get(r["tier"], "#a9b0b4")
        search = " ".join([r["track"], r["verdict"], r["direction"] or "", r["tier"]]).lower()
        out.append(f"""<div class="item" data-search="{e(search)}"><div class="trow">
  <span class="rank mono">{r['rank']}</span>
  <span class="tname">{e(r['track'])} <span class="tag gray">{e(r['tier'])}</span></span>
  <span class="tverdict">{e(r['verdict'])}</span>
  <span class="tnum"><div class="bar" title="{r['score']:.0f} 分">
    <i style="width:{min(r['score'],100):.0f}%;background:{color}"></i></div>
    <b class="mono" style="font-size:12px">{r['score']:.0f}</b></span>
  <span class="tnum mono">{r['hit']:.2f}×</span>
  <span class="tnum mono">{r['supply']}</span>
</div></div>""")
    return '<div class="list">' + head + "".join(out) + "</div>"


def lead_sentence(bundle: dict, ins: dict) -> str:
    rows = ins["track_rows"]
    good = [r["track"] for r in rows if r["hit"] >= 1.2 and r["fit"] >= 0.6][:2]
    low = [r for r in rows if r["hit"] < 1.0]
    worst = max(low, key=lambda r: r["supply"]) if low else None
    meta = ins["meta"]
    parts = []
    if good:
        parts.append(f"优先试水 <em>{e('、'.join(good))}</em> 这类「头部命中大于 1×」的赛道"
                     "（用更少供给抢到更多曝光）")
    if worst:
        parts.append(f"避开 <span class=\"warn\">在 {e(worst['track'])} 做泛品类堆量</span>"
                     f"（{worst['supply']} 款供给、命中 {worst['hit']:.2f}×）")
    parts.append(f"当前 {meta['days']} 个统计日里只有 <em>{meta['complete_days']} 天</em>含热度口径，"
                 "流量类结论以这几天为准")
    return "；".join(parts) + "。"


def day_stream(bundle: dict, ins: dict, prefix: str = "") -> str:
    days, weeks_meta = bundle["days"], bundle.get("weeks_meta", {})
    by_week: dict[str, list[str]] = {}
    for k, d in days.items():
        by_week.setdefault(d.get("week") or "未分类", []).append(k)
    groups = []
    for wk in sorted(by_week, reverse=True):
        meta = weeks_meta.get(wk, {})
        dates = sorted(by_week[wk], reverse=True)
        lines = []
        for k in dates:
            d = days[k]
            st = d.get("stats", {})
            brief = ins["day_briefs"].get(k, "")
            tags = list(d.get("category_map", {}).keys())[:3]
            nums = [f"收录 {num(st.get('new'))}", f"开分 {pct(st.get('open_rate'))}",
                    f"中位热度 {num(st.get('median'))}", f"峰值 {num(st.get('peak'))}"]
            nums_html = "".join(
                f'<span class="{"ok" if d.get("complete") else ""}">{e(x)}</span>' for x in nums)
            kind = "完整快报" if d.get("complete") else "轻量快照"
            search = " ".join([k, brief, kind, " ".join(tags), wk]).lower()
            lines.append(f"""<div class="item" data-search="{e(search)}"><div class="dline">
  <div class="dtime mono"><b>{e(k[5:])}</b>{e(dweek(k))}</div>
  <div class="dbody"><div class="t">
    <span class="tag {"green" if d.get("complete") else "amber"}">{e(kind)}</span>
    <a href="{prefix}daily/{e(k)}.html">{e(k)} 快报</a></div>
    <div class="s">{e(brief)}</div><div class="nums">{nums_html}</div></div>
  <a class="dlink" href="{prefix}daily/{e(k)}.html">查看 →</a>
</div></div>""")
        head = (f'<div class="dayhead"><b>{e(wk)}</b>'
                f'<span>{e(meta.get("start", ""))} ~ {e(meta.get("end", ""))} · {len(dates)} 期</span></div>')
        groups.append(f'<div class="daygroup" data-group="1">{head}{"".join(lines)}</div>')
    return "".join(groups)


def week_stream(bundle: dict, ins: dict, prefix: str = "") -> str:
    rows = []
    for wk, w in reversed(list(bundle["weeks"].items())):
        brief = ins["week_briefs"].get(wk, "")
        s = w["summary"]
        search = " ".join([wk, brief, w["start"], w["end"]]).lower()
        rows.append(f"""<div class="item" data-search="{e(search)}"><div class="dline">
  <div class="dtime mono"><b>{e(wk)}</b>{e(s['days'])}/7 天</div>
  <div class="dbody"><div class="t"><a href="{prefix}weekly/{e(wk)}.html">{e(w['start'])} ~ {e(w['end'])}</a>
    <span class="tag gray">完整度 {pct(w['coverage'])}</span></div>
    <div class="s">{e(brief)}</div></div>
  <a class="dlink" href="{prefix}weekly/{e(wk)}.html">周报 →</a>
</div></div>""")
    return '<div class="list">' + "".join(rows) + "</div>"


# ---------------------------------------------------------------------------
# 首页
# ---------------------------------------------------------------------------

def index_page(bundle: dict, status: dict, ins: dict) -> str:
    meta = ins["meta"]
    badges = (f"最新 {bundle.get('latest_day') or '—'} · 日报 {meta['days']} 期 · "
              f"周报 {meta['weeks']} 期 · 规律 {meta['total']} 条")
    body = lead_block("一句话看懂现在", lead_sentence(bundle, ins))
    body += example_chips(ins.get("headline_examples", []), "这句话由这些作品支撑")
    body += section(
        "本期规律", f"{meta['total']} 条 · 跨 {meta['days']} 个统计日",
        "按显著度排序，点击任意一行展开证据与可执行建议。标注「多期反复出现」的结论比单日信号更可信。",
        insight_list(ins["items"]), more=("全部归档", "archive.html"))
    body += section(
        "赛道机会榜", f"{len(ins['track_rows'])} 个赛道 · 全部归档汇总",
        "命中效率 &gt; 1× 表示用更少供给抢到更多头部席位；AI 适配度低意味着做出来风险高。分数为长期结构，不是当期结论。",
        track_list(ins["track_rows"]))
    body += section(
        "每日快报流", f"{meta['days']} 期 · 按 ISO 周倒序",
        "绿色为含热度的完整快报，橙色为仅含上架 / 评分 / 标签的轻量快照。轻量快照不参与热度类指标。",
        day_stream(bundle, ins), more=("全部归档", "archive.html"), group=True)
    body += section(
        "每周周报", f"{meta['weeks']} 期",
        "周报按 ISO 自然周聚合已有统计日，缺数据的日期不会被补齐，完整度 = 有数据天数 / 7。",
        week_stream(bundle, ins), more=("全部归档", "archive.html"))

    live = ("在线采集已启用" if status.get("live_ok") else
            "在线采集未成功 / 未启用（沙箱常被 WAF 以 405 拦截）")
    today_ok = "已生成" if status.get("today_ready") else "等待新数据（不伪造空白日报）"
    body += section(
        "数据状态与接入方式", f"今日 {status.get('today', '')}",
        "站点每天重新生成；没有新数据只重算已有内容，不会制造空记录。",
        f"""<div class="card"><div class="meta">
<span class="pill">{e(badges)}</span><span class="pill">今日快报：{e(today_ok)}</span>
<span class="pill">{e(live)}</span><span class="pill">最近抓取：{e(status.get('last_fetch') or '—')}</span></div>
<p>数据源：站内 webapiv2 榜单接口、榜单页、「TapTap制造」标签页、游戏日历、制造频道每日快报。
只读取公开可访问数据，不绕过登录与鉴权。</p>
<pre># 常驻服务（自带调度 + 在线采集，推荐）
python3 run.py serve --port 8000 --fetch

# 或系统定时任务：每天 09:00 一次检查，周一那次顺带生成周报
0 9 * * * cd /path/to/taptap-maker-radar &amp;&amp; python3 run.py tick --fetch

# 不翻网页，直接在终端看跨期规律
python3 run.py insights --kind 机会
python3 run.py status

# 手动抓一次并重建
python3 run.py refresh --days 7 --proxy http://127.0.0.1:7890
python3 run.py build</pre>
<p class="note">详细口径、评分模型与已知局限见 <a href="about.html" style="color:var(--accent)">关于 / 口径</a>。</p></div>""")
    return shell("首页 · 规律", body, "home", "",
                 subtitle=badges, tools=filter_tools(),
                 generated=bundle.get("generated_at", ""))


# ---------------------------------------------------------------------------
# 日报页 / 周报页
# ---------------------------------------------------------------------------

def pager(prev: str | None, nxt: str | None, base: str) -> str:
    a = f'<a href="{base}/{e(prev)}.html">← 上一期 {e(prev)}</a>' if prev else "<span>已是最早一期</span>"
    b = f'<a href="{base}/{e(nxt)}.html">{e(nxt)} 下一期 →</a>' if nxt else "<span>已是最新一期</span>"
    return f'<div class="pager">{a}{b}</div>'


def nums_row(d: dict) -> str:
    st = d.get("stats", {})
    return '<div class="nums">' + "".join(
        f'<span>{e(k)} <b>{e(v)}</b></span>' for k, v in [
            ("收录", num(st.get("new"))), ("热度中位", num(st.get("median"))),
            ("热度均值", num(st.get("mean"))), ("头部峰值", num(st.get("peak"))),
            ("开分率", pct(st.get("open_rate"))), ("纯占位", pct(st.get("zero_rate"))),
        ]) + "</div>"


def signal_list(signals: list[str]) -> str:
    rows = "".join(
        f'<div class="item" data-search="{e(s.lower())}"><div class="row">'
        f'<div class="rank mono">{i}</div><div class="rowmain"><div class="ttl" '
        f'style="font-weight:500;font-size:12.5px">{e(s)}</div></div></div></div>'
        for i, s in enumerate(signals, 1))
    return '<div class="list">' + rows + "</div>"


def hbars(items: list[tuple[str, float]], color: str = "#3b6ea5") -> str:
    if not items:
        return '<p class="note">本期无数据</p>'
    mx = max([v for _, v in items] + [1])
    return "".join(
        f'<div style="display:flex;align-items:center;gap:9px;margin:5px 0">'
        f'<span style="width:88px;flex:none;font-size:11.5px" class="muted">{e(k)}</span>'
        f'<span style="flex:1"><span class="bar" style="display:block">'
        f'<i style="width:{v/mx*100:.0f}%;background:{color}"></i></span></span>'
        f'<b class="mono" style="width:42px;text-align:right;font-size:11.5px">{v:.0f}</b></div>'
        for k, v in items)


def example_chips(examples: list[dict], label: str = "支撑实例") -> str:
    """建议 / 洞察后面的具体游戏例证，每条都可点开作品页核对。"""
    if not examples:
        return ""
    rows = []
    for x in examples:
        url = x.get("url") or ""
        name = (f'<a href="{e(url)}" target="_blank" rel="noopener">{e(x["name"])} ↗</a>'
                if url else e(x["name"]))
        rows.append(f'<div class="exitem"><b>{name}</b>'
                    f'<span class="exm">{e(x.get("metric", ""))}</span>'
                    f'<div class="exwhy">{e(x.get("why", ""))}</div></div>')
    return (f'<div class="exbox"><div class="lbl">{e(label)} · 作品页已核实</div>'
            + "".join(rows) + "</div>")


def direction_cards(dirs: list[dict]) -> str:
    out = []
    for x in dirs:
        out.append(
            f'<div class="card"><div class="meta"><span class="pill">{e(x.get("track", ""))}</span>'
            f'<span class="pill">机会分 {float(x.get("track_score") or 0):.0f}</span>'
            f'<span class="pill">开发量 {e(x.get("effort", "—"))}</span>'
            f'{"<span class=pill>经验估值 · 数据缺口</span>" if x.get("estimated") else ""}</div>'
            f'<h3>{e(x["title"])}</h3><p><b>切入点：</b>{e(x["hook"])}</p>'
            f'<p><b>玩法骨架：</b>{e(x["skeleton"])}</p>'
            f'<p class="pit"><b>避坑：</b>{e(x["pitfall"])}</p>'
            f'{example_chips(x.get("examples", []), "该方向的实例")}</div>')
    return "".join(out)


def case_cards(items: list[dict], side: str) -> str:
    """机会 / 避坑的典型案例：一句结论 + 指标 + 逐条归因 + 行动建议 + 来源链接。"""
    if not items:
        return '<p class="note">本期没有可判定的案例样本。</p>'
    good = side == "good"
    out = []
    for x in items:
        metrics: list[str] = []
        if x.get("heat_text"):
            metrics.append(f"热度 {x['heat_text']}")
        elif x.get("heat") is not None:
            metrics.append(f"热度 {x['heat']:.0f}")
        if x.get("rating") is not None:
            metrics.append(f"评分 {x['rating']:.1f}")
        if x.get("comments") is not None:
            metrics.append(f"评论 {x['comments']:.0f}")
        if x.get("rank"):
            metrics.append(f"第 {x['rank']} 名")
        if x.get("track"):
            metrics.append(x["track"])
        if x.get("tags"):
            metrics.append("·".join(x["tags"][:3]))
        if x.get("date"):
            metrics.append(x["date"])
        badges = (f'<span class="tag {"green" if good else "red"}">'
                  f'{"成功案例" if good else "失败案例"}</span>')
        if x.get("off_period"):
            badges += f'<span class="tag amber">{e(x["period_label"])}</span>'
        if x.get("verified"):
            badges += '<span class="tag green">作品页已核实</span>'
        src = (f'<a class="csrc" href="{e(x["url"])}" target="_blank" rel="noopener">'
               f'{e(x["source_label"])} ↗</a>') if x.get("url") else ""
        reasons = "".join(f"<li>{e(r)}</li>" for r in x.get("reasons", []))
        pills = "".join(f"<span>{e(m)}</span>" for m in metrics)
        out.append(f"""<div class="case{'' if good else ' bad'}">
<div class="chead"><b>{e(x['name'])}</b>{badges}{src}</div>
<div class="cmetrics">{pills}</div>
<div class="verdict">{e(x['verdict'])}</div>
<ol>{reasons}</ol>
<div class="lesson">{e(x['lesson'])}</div>
<div class="clink">{e(x['link'])}</div>
</div>""")
    return "".join(out)


def source_block(sources: dict, extra: str = "") -> str:
    """把「这条数据来自哪个网页」列成可点开的清单。"""
    sources = sources or {}
    pages = sources.get("pages", [])
    if not pages:
        return '<p class="note">本期没有可标注的来源网页。</p>'
    rows = []
    for p in pages:
        url = p.get("url") or ""
        link = (f'<a class="surl" href="{e(url)}" target="_blank" rel="noopener">{e(url)} ↗</a>'
                if url else '<span class="surl muted">未提供链接</span>')
        extra_links = ""
        if p.get("extra_urls"):
            urls = p["extra_urls"]
            shown = "".join(
                f'<a class="surl" href="{e(u)}" target="_blank" rel="noopener">'
                f'{e(u.split("/")[-1].split("?")[0])}</a> ' for u in urls[:8])
            more = f' <span class="muted">…共 {len(urls)} 个日期</span>' if len(urls) > 8 else ""
            extra_links = f'<div class="snote">覆盖日期：{shown}{more}</div>'
        rows.append(f"""<div class="srcrow"><div class="sbody">
<b>{e(p['label'])}</b><span class="skind">{e(p['kind'])}</span>
<div>{link}</div><div class="snote">{e(p['note'])}</div>{extra_links}</div>
<div class="scnt">{p['records']} 条记录<br/>{p['pages']} 个来源页</div></div>""")
    notes = []
    if sources.get("detail_count"):
        notes.append(f"另有 {sources['detail_count']} 条记录带作品详情页链接。"
                     + e(sources.get("detail_note", "")))
    if extra:
        notes.append(e(extra))
    tail = "".join(f'<p class="note" style="margin-top:8px">{n}</p>' for n in notes)
    return '<div class="list">' + "".join(rows) + "</div>" + tail


def daily_page(key: str, bundle: dict, ins: dict) -> str:
    days = bundle["days"]
    d = days[key]
    keys = sorted(days)
    i = keys.index(key)
    prev, nxt = (keys[i - 1] if i > 0 else None), (keys[i + 1] if i + 1 < len(keys) else None)
    kind = "完整快报" if d.get("complete") else "轻量快照"

    body = f'<div class="crumb"><a href="../index.html">首页</a> / <a href="../archive.html">归档</a> / 日报 {e(key)}</div>'
    body += lead_block(f"{key} · {kind} · {dweek(key)}", e(ins["day_briefs"].get(key, "")))
    body += nums_row(d)
    body += section("本期要点", f"{len(d.get('signals', []))} 条",
                    "单日波动大，别拿一天下结论；跨期反复出现的信号在首页「本期规律」里。",
                    signal_list(d.get("signals", [])))

    cmap, cdelta = d.get("category_map", {}), d.get("category_delta", {})
    cat_rows = "".join(
        f"<tr><td><b>{e(k)}</b></td><td class='n'>{v}</td>"
        f"<td class='n'>{cdelta.get(k, {}).get('delta', 0):+d}</td></tr>"
        for k, v in list(cmap.items())[:12])
    body += section("品类地图", f"{len(cmap)} 个主标签",
                    "主标签口径，对齐制造频道每日快报；「较上期」为供给款数变化。",
                    f'<div class="split"><div class="card">{hbars(list(cmap.items())[:9])}</div>'
                    f'<div class="tablebox"><table><thead><tr><th>标签</th><th class="n">本期</th>'
                    f'<th class="n">较上期</th></tr></thead><tbody>{cat_rows}</tbody></table></div></div>')

    top = d.get("top_works", [])
    if top:
        tr = "".join(
            f"<tr><td class='n'>{num(w['rank'])}</td><td><b>{e(w['name'])}</b>"
            f"{'' if w['name_exact'] else ' <span class=muted>（名称未精确还原）</span>'}</td>"
            f"<td class='n'>{num(w['heat'])}</td><td class='n'>{num(w['rating'])}</td>"
            f"<td class='n'>{num(w['comments'])}</td><td>{e('·'.join(w['tags']))}</td></tr>"
            for w in top)
        top_html = (f'<div class="tablebox"><table><thead><tr><th class="n">#</th><th>作品</th>'
                    f'<th class="n">热度</th><th class="n">评分</th><th class="n">评论</th>'
                    f'<th>标签</th></tr></thead><tbody>{tr}</tbody></table></div>')
    else:
        top_html = '<p class="note">本期为轻量快照，没有热度排名数据。</p>'
    body += section("当日头部作品", f"{len(top)} 款",
                    "按热度排名。连写榜单里的名称与作者无法 100% 可靠切分，能通过标杆清单还原的已标注。",
                    top_html)

    tracks = d.get("tracks", [])
    if tracks:
        tr = "".join(
            f"<tr><td><b>{e(t['track'])}</b></td><td class='n'>{t['score']:.1f}</td>"
            f"<td class='n'>{t['supply']}</td><td class='n'>{t['yield']:.0f}</td>"
            f"<td class='n'>{t['hit_efficiency']:.2f}×</td></tr>" for t in tracks)
        track_html = (f'<div class="tablebox"><table><thead><tr><th>赛道</th><th class="n">机会分</th>'
                      f'<th class="n">供给</th><th class="n">单款均热</th><th class="n">命中效率</th>'
                      f'</tr></thead><tbody>{tr}</tbody></table></div>')
    else:
        track_html = '<p class="note">本期无含热度样本，未计算机会分。</p>'
    cases = d.get("cases", {})
    opp_inner = track_html
    if cases.get("good"):
        opp_inner += (
            '<p class="note" style="margin:13px 0 7px"><b>对应案例 · 为什么跑出来了</b><br/>'
            + e(cases.get("coverage_note", "")) + '</p>'
            + case_cards(cases["good"], "good"))
    body += section("赛道机会与成功案例",
                    f"{len(tracks)} 个赛道 · {len(cases.get('good', []))} 个案例",
                    "单位供给回报与头部命中效率权重最高。案例归因基于公开可观测指标推断，完整口径见关于页。",
                    opp_inner)

    dirs = d.get("directions", [])[:3]
    if dirs:
        body += section("本期建议方向", f"{len(dirs)} 个",
                        "小成本原型优先，别一上来做长线内容。", direction_cards(dirs))

    avoid_rows = "".join(
        f'<div class="item"><div class="row"><div class="rank">!</div><div class="rowmain">'
        f'<div class="ttl">{e(a["title"])}</div><div class="subline">{e(a["reason"])}</div>'
        f'</div></div></div>' for a in d.get("avoid", []))
    avoid_inner = f'<div class="list">{avoid_rows}</div>' if avoid_rows else ""
    if cases.get("bad"):
        avoid_inner += (
            '<p class="note" style="margin:13px 0 7px"><b>对应案例 · 为什么没跑出来</b><br/>'
            + e(cases.get("method", "")) + '</p>'
            + case_cards(cases["bad"], "bad"))
    if avoid_inner:
        body += section("避坑清单与失败案例",
                        f"{len(d.get('avoid', []))} 条规则 · {len(cases.get('bad', []))} 个案例",
                        "赛道分衡量流量机会，不等于适合你做；下面是具体作品与逐条归因。",
                        avoid_inner)

    hl = d.get("highlights", [])
    if hl:
        body += section("标杆作品", f"{len(hl)} 款",
                        "展示名与评分来自快报连写榜单的人工核对，非作品页核实口径；具体案例以已核实档案为准。",
                        '<div class="list">' + "".join(
                            f'<div class="item"><div class="row"><div class="rank">·</div>'
                            f'<div class="rowmain"><div class="ttl">{e(h["name"])}</div>'
                            f'<div class="subline">{e(h.get("rating", "—"))} 分 · 热度 {e(h.get("heat", "—"))} · '
                            f'{e(h.get("note", ""))}</div></div></div></div>' for h in hl) + '</div>')

    srcs = d.get("source_pages", {})
    body += section("本期数据来自哪些网页", f"{len(srcs.get('pages', []))} 类来源",
                    "点开即可核对原始页面；/app/{id} 是单条作品落地页，不计入采集来源。",
                    source_block(srcs, extra=srcs.get("method", "")))

    body += pager(prev, nxt, ".")
    return shell(f"日报 {key}", body, "daily", "../",
                 subtitle=f"{key} · {dweek(key)} · {kind} · {d.get('count', 0)} 条记录 · {d.get('week', '')}",
                 tools='<a class="chip" href="../archive.html">全部归档</a>'
                       '<a class="chip" href="../weekly.html">每周周报</a>',
                 generated=bundle.get("generated_at", ""))


def weekly_page(key: str, bundle: dict, ins: dict) -> str:
    weeks = bundle["weeks"]
    w = weeks[key]
    keys = sorted(weeks)
    i = keys.index(key)
    prev, nxt = (keys[i - 1] if i > 0 else None), (keys[i + 1] if i + 1 < len(keys) else None)
    s = w["summary"]

    body = f'<div class="crumb"><a href="../index.html">首页</a> / <a href="../archive.html">归档</a> / 周报 {e(key)}</div>'
    body += lead_block(f"{key} · {w['start']} ~ {w['end']}", e(ins["week_briefs"].get(key, "")))
    body += '<div class="nums">' + "".join(
        f'<span>{e(k)} <b>{e(v)}</b></span>' for k, v in [
            ("有数据天数", f"{s['days']}/7"), ("完整快报", num(s.get("complete_days"))),
            ("收录记录", num(s.get("total_records"))), ("日均中位热度", num(s.get("avg_median"))),
            ("周期峰值", num(s.get("peak"))), ("平均开分率", pct(s.get("open_rate"))),
            ("零互动占比", pct(s.get("zero_rate"))), ("完整度", pct(w.get("coverage"))),
        ]) + "</div>"

    body += section("本周信号", f"{len(w.get('signals', []))} 条",
                    "按 ISO 自然周聚合已有统计日；缺数据的日期不会被伪造。",
                    signal_list(w.get("signals", [])))

    tracks = w.get("tracks", [])
    if tracks:
        tr = "".join(
            f"<tr><td><b>{e(t['track'])}</b></td><td class='n'>{t['score']:.1f}</td>"
            f"<td class='n'>{t['supply']}</td><td class='n'>{t['yield']:.0f}</td>"
            f"<td class='n'>{t['hit_efficiency']:.2f}×</td>"
            f"<td class='n'>{float(t.get('rating_mean') or 0):.2f}</td></tr>" for t in tracks)
        track_html = (f'<div class="tablebox"><table><thead><tr><th>赛道</th><th class="n">机会分</th>'
                      f'<th class="n">供给</th><th class="n">单款均热</th><th class="n">命中效率</th>'
                      f'<th class="n">均分</th></tr></thead><tbody>{tr}</tbody></table></div>')
    else:
        track_html = ('<p class="note">本周含热度的样本不足 8 条，未计算机会分；'
                      '请参考下方品类迁移与方向建议。</p>')
    cases = w.get("cases", {})
    opp_inner = track_html
    if cases.get("good"):
        opp_inner += (
            '<p class="note" style="margin:13px 0 7px"><b>对应案例 · 为什么跑出来了</b><br/>'
            + e(cases.get("coverage_note", "")) + '</p>'
            + case_cards(cases["good"], "good"))
    body += section("赛道机会与成功案例",
                    f"{len(tracks)} 个赛道 · {len(cases.get('good', []))} 个案例",
                    "对本周全部统计日聚合计算：单位供给回报与头部命中效率权重最高。"
                    "案例归因基于公开可观测指标推断，完整口径见关于页。",
                    opp_inner)

    cmap, cdelta = w.get("category_map", {}), w.get("category_delta", {})
    rows = "".join(
        f"<tr><td><b>{e(k)}</b></td><td class='n'>{v}</td>"
        f"<td class='n'>{cdelta.get(k, {}).get('delta', 0):+d}</td></tr>"
        for k, v in list(cmap.items())[:12])
    rising = [f"{k} +{v['delta']}" for k, v in w.get("rising", []) if "TapTap制造" not in k]
    falling = [f"{k} {v['delta']}" for k, v in w.get("falling", []) if "TapTap制造" not in k]
    body += section("品类迁移", "供给升温 / 退潮",
                    "升温赛道要留意拥挤；退潮可能意味着口味转移，也可能只是竞争变小。",
                    f'<div class="split"><div class="card">{hbars(list(cmap.items())[:9], "#0f8f7e")}'
                    f'<p style="margin-top:10px"><b>升温：</b>{e("、".join(rising) or "—")}</p>'
                    f'<p><b>退潮：</b>{e("、".join(falling) or "—")}</p></div>'
                    f'<div class="tablebox"><table><thead><tr><th>标签</th><th class="n">本周</th>'
                    f'<th class="n">较上周</th></tr></thead><tbody>{rows}</tbody></table></div></div>')

    buried = w.get("buried", [])
    if buried:
        br = "".join(
            f"<tr><td><b>{e(b['name'])}</b></td><td>{e(b['date'])}</td>"
            f"<td class='n'>{num(b['rating'])}</td><td class='n'>{num(b['heat'])}</td>"
            f"<td>{e('·'.join(b['tags']))}</td></tr>" for b in buried)
        body += section("被埋没的高分作品", f"{len(buried)} 款",
                        "评分 ≥ 8.5 且热度低于同期中位：质量在线但没推开，往往差在题材或标题钩子。",
                        f'<div class="tablebox"><table><thead><tr><th>作品</th><th>日期</th>'
                        f'<th class="n">评分</th><th class="n">热度</th><th>标签</th>'
                        f'</tr></thead><tbody>{br}</tbody></table></div>')

    dirs = w.get("directions", [])
    if dirs:
        body += section("本周推荐方向", f"{len(dirs)} 个",
                        "排序综合考虑机会分与 AI 制造适配度；标注经验估值的方向缺少对应标签数据。",
                        direction_cards(dirs))

    avoid_rows = "".join(
        f'<div class="item"><div class="row"><div class="rank">!</div><div class="rowmain">'
        f'<div class="ttl">{e(a["title"])}</div><div class="subline">{e(a["reason"])}</div>'
        f'</div></div></div>' for a in w.get("avoid", []))
    avoid_inner = f'<div class="list">{avoid_rows}</div>' if avoid_rows else ""
    if cases.get("bad"):
        avoid_inner += (
            '<p class="note" style="margin:13px 0 7px"><b>对应案例 · 为什么没跑出来</b><br/>'
            + e(cases.get("method", "")) + '</p>'
            + case_cards(cases["bad"], "bad"))
    if avoid_inner:
        body += section("避坑清单与失败案例",
                        f"{len(w.get('avoid', []))} 条规则 · {len(cases.get('bad', []))} 个案例",
                        "赛道分衡量流量机会，不等于适合你做；下面是具体作品与逐条归因。",
                        avoid_inner)

    srcs = w.get("source_pages", {})
    body += section("本周数据来自哪些网页", f"{len(srcs.get('pages', []))} 类来源",
                    "按本周收录记录反查；同一网页的多条记录合并展示。",
                    source_block(srcs, extra=srcs.get("method", "")))

    body += pager(prev, nxt, ".")
    return shell(f"周报 {key}", body, "weekly", "../",
                 subtitle=f"{w['start']} ~ {w['end']} · 覆盖 {s['days']}/7 天 · 完整度 {pct(w['coverage'])}",
                 tools='<a class="chip" href="../archive.html">全部归档</a>'
                       '<a class="chip" href="../daily.html">每日快报</a>',
                 generated=bundle.get("generated_at", ""))


# ---------------------------------------------------------------------------
# 归档 / 关于 / 跳转
# ---------------------------------------------------------------------------

def archive_page(bundle: dict, ins: dict) -> str:
    body = lead_block("全部归档", f"共 <em>{len(bundle['days'])}</em> 期日报、"
                                 f"<em>{len(bundle['weeks'])}</em> 期周报。"
                                 "按 ISO 周分组，缺数据的日期留空，不补造。")
    body += section("每日快报", f"{len(bundle['days'])} 期",
                    "绿色为含热度的完整快报，橙色为仅含上架 / 评分 / 标签的轻量快照。",
                    day_stream(bundle, ins), group=True)
    wk_rows = "".join(
        f"<tr><td><a href='weekly/{e(k)}.html'><b>{e(k)}</b></a></td>"
        f"<td>{e(v['start'])} ~ {e(v['end'])}</td><td class='n'>{v['summary']['days']}/7</td>"
        f"<td class='n'>{v['summary']['complete_days']}</td>"
        f"<td class='n'>{v['summary']['total_records']}</td>"
        f"<td class='n'>{pct(v['coverage'])}</td>"
        f"<td>{e(ins['week_briefs'].get(k, ''))}</td></tr>"
        for k, v in reversed(list(bundle["weeks"].items())))
    body += section("每周周报", f"{len(bundle['weeks'])} 期",
                    "完整度 = 有数据天数 / 7；不足一半时结论只作方向参考。",
                    f'<div class="tablebox"><table><thead><tr><th>周期</th><th>范围</th>'
                    f'<th class="n">有数据</th><th class="n">完整快报</th><th class="n">记录</th>'
                    f'<th class="n">完整度</th><th>一句话</th></tr></thead>'
                    f'<tbody>{wk_rows}</tbody></table></div>')
    body += section("规律索引", f"{ins['meta']['total']} 条",
                    "跨期归纳的结论，按显著度排序；和首页是同一份数据。",
                    insight_list(ins["items"], expanded=0))
    return shell("全部归档", body, "archive", "",
                 subtitle=f"{len(bundle['days'])} 期日报 · {len(bundle['weeks'])} 期周报",
                 tools=filter_tools(), generated=bundle.get("generated_at", ""))


def about_page(bundle: dict, status: dict, ins: dict) -> str:
    body = lead_block("这是什么", "一个持续追踪「哪类 TapTap 制造 AI 小游戏更容易拿到流量」的站点："
                                 "每天出快报、每周出周报，并把多期数据里反复出现的规律直接摆在首页。")
    body += section("流水线", "采集 → 归档 → 归纳 → 发布",
                    "每一层都只处理公开数据，失败时降级、不伪造。",
                    """<div class="card"><ul class="plain">
<li><b>采集</b>：站内 webapiv2 榜单接口 + 榜单页 /「TapTap制造」标签页 / 游戏日历 / 制造频道每日快报</li>
<li><b>归档</b>：按统计日切片为 <code>data/days/YYYY-MM-DD.json</code>，新数据增量合并去重</li>
<li><b>归纳</b>：日报看单日波动，周报按 ISO 周聚合，规律层跨期找反复出现的信号</li>
<li><b>发布</b>：输出纯静态 <code>site/</code> 与 <code>api/*.json</code>（latest / days / weeks / insights / search / status），任意静态服务器可托管</li>
</ul></div>""")
    body += section("评分模型", "机会分 = 100 × Σ(权重 × 归一化分项)",
                    "核心假设来自快报反复验证的现象：供给多 ≠ 回报高。",
                    """<div class="tablebox"><table><thead><tr><th>分项</th><th class="n">权重</th><th>含义</th></tr></thead><tbody>
<tr><td>单位供给回报</td><td class="n">28%</td><td>品类总热度 ÷ 供给数量</td></tr>
<tr><td>头部命中效率</td><td class="n">22%</td><td>Top10 席位占比 ÷ 供给占比，&gt;1 表示以少量供给抢到更多头部</td></tr>
<tr><td>需求强度</td><td class="n">16%</td><td>累计 / 平均热度，最近统计日加权 1.5×</td></tr>
<tr><td>蓝海度</td><td class="n">14%</td><td>1 − 供给占比</td></tr>
<tr><td>真实参与</td><td class="n">10%</td><td>开分率、均分、评论数</td></tr>
<tr><td>AI 制造适配度</td><td class="n">10%</td><td>规则 / 数值 / 文本驱动得分高，实时联机与 3D 物理得分低</td></tr>
</tbody></table></div>
<p class="note" style="margin-top:9px">一款作品可同时归属多个赛道，各赛道供给占比之和可大于 100%。
开分率只按每日快报样本算；均分合并标签页 / 日历 / 榜单的评分以提高代表性。</p>""")
    body += section("命令速查", "CLI", "所有命令都在项目根目录执行。",
                    """<pre># 从内置快照重建归档 + 全部网页
python3 run.py build

# 常驻服务（自带每日 / 每周调度 + 在线采集）
python3 run.py serve --port 8000 --fetch

# 供 cron 调用的一次检查（到点才执行、幂等，--fetch 才会主动采集）
python3 run.py tick --fetch

# 直接看跨期规律（可按类型筛选，加 --json 导出）
python3 run.py insights --kind 机会
python3 run.py insights --json

# 查看指定期摘要（加 --json 输出结构化数据）
python3 run.py daily  --date 2026-08-27
python3 run.py weekly --week 2026-W35
python3 run.py status

# 接入一次在线抓取并重建
python3 run.py refresh --days 7 --proxy http://127.0.0.1:7890

# 导入自己的样本（CSV：name,tags,rating,heat,comments,date,source）
python3 run.py ingest --file my_games.csv --date 2026-12-06</pre>""")
    live = ("成功" if status.get("live_ok") else
            ("未成功 / 未启用" if status.get("live_ok") is False else "未启用"))
    verified = bundle.get("verified_games", [])
    vm = bundle.get("verified_meta", {})
    if verified:
        vrows = "".join(
            f'<div class="srcrow"><div class="sbody"><b>{e(g["name"])}</b>'
            f'<span class="skind">作品页已核实</span>'
            f'<div><a class="surl" href="{e(g["url"])}" target="_blank" rel="noopener">'
            f'{e(g["url"])} ↗</a></div>'
            f'<div class="snote">热度 {e(g.get("heat") or "—")} · 关注 {e(g.get("follow") or "—")}'
            f' · 评分 {e(g.get("rating") if g.get("rating") is not None else "作品页未显示")}'
            f' · 标签 {e("、".join(g.get("tags") or []))}</div>'
            f'<div class="snote">{e(g.get("note", ""))}</div></div></div>' for g in verified)
        body += section("已核实作品档案", f"{len(verified)} 款 · 核实于 {e(vm.get('verified_at') or '—')}",
                        e(vm.get("note") or "数据逐页取自作品详情页，未显示的指标留空。"),
                        f'<div class="list">{vrows}</div>')
        if vm.get("method"):
            body += f'<p class="note">{e(vm["method"])}</p>'
    catalog = bundle.get("source_catalog", [])
    if catalog:
        crows = "".join(
            f'<div class="srcrow"><div class="sbody"><b>{e(c["label"])}</b>'
            f'<span class="skind">{e(c["kind"])}</span>'
            f'<div><a class="surl" href="{e(c["url"])}" target="_blank" rel="noopener">'
            f'{e(c["url"])} ↗</a></div>'
            f'<div class="snote">{e(c["note"])}</div></div></div>' for c in catalog)
        body += section("数据来源网页清单", f"{len(catalog)} 个网页",
                        "每期日报 / 周报底部还会按当期记录反查「本期数据来自哪些网页」；这里是全站口径。",
                        f'<div class="list">{crows}</div>')
    cm = bundle.get("case_method", "")
    if cm:
        body += section("典型案例口径", "好坏案例怎么来的",
                        "案例只用于说明机会与避坑，不构成平台官方结论。",
                        f'<div class="card"><p class="note">{e(cm)}</p>'
                        '<ul class="plain">'
                        '<li>具体游戏只来自已核实的作品详情页，每款都带可点开的 /app/{id} 链接</li>'
                        '<li>作品页没显示评分时留空，不拿榜单页 / 快报的评分冒充作品页数据</li>'
                        '<li>热度 / 关注保留页面原样文本（如「12 万」），换算值只用于排序</li>'
                        '<li>每条洞察与方向建议都挂至少 1 个已核实作品，并写明它为什么支撑该结论</li>'
                        '<li>连写快报只用于统计；名称切分不可靠时不点名，不编造作品指标</li>'
                        '</ul></div>')
    body += section("数据来源与已知局限", "合规口径",
                    "只读取公开可访问数据，不绕过登录与鉴权，不抓取用户隐私，低频 + 缓存。",
                    f"""<div class="card"><p class="note">{e(COMPLIANCE)}</p>
<p class="note" style="margin-top:8px">当前状态：在线采集{e(live)}，最近抓取 {e(status.get('last_fetch') or '—')}；
最新统计日 {e(bundle.get('latest_day') or '—')}；{ins['meta']['complete_days']}/{ins['meta']['days']} 天含热度口径。</p>
<ul class="plain">
<li>热度是平台曝光量，不是真实玩家数；评分与评论才代表参与</li>
<li>每日快报只覆盖当日首发新品，不含长尾老作品</li>
<li>连写榜单只用于统计，具体游戏一律以作品详情页核实结果为准，不确定的不点名</li>
<li>制造频道标签体系不含「文字 / 剧情」类目，该方向以官方周报与聚光灯榜旁证给出经验估值</li>
<li>站内接口结构可能变动，工具对失败做了降级；建议连续积累 2~4 周再做投入决策</li>
</ul></div>""")
    return shell("关于 / 口径", body, "about", "",
                 subtitle="数据口径、评分模型、自动化与合规说明",
                 generated=bundle.get("generated_at", ""))


def _redirect(label: str, folder: str, key: str | None, title: str, active: str) -> str:
    if not key:
        return shell(title, '<section class="sec"><p class="note">暂无数据</p></section>', active)
    target = f"{folder}/{e(key)}.html"
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"/>
<meta http-equiv="refresh" content="0;url={target}"/>
<title>{e(title)} · {e(SITE_NAME)}</title>
<link rel="stylesheet" href="assets/style.css"/></head><body>
<div class="jump"><div class="box">正在跳转到{e(label)} <a href="{target}" style="color:var(--accent)"><b>{e(key)}</b></a> …
<p style="margin:10px 0 0"><a href="archive.html" style="color:var(--accent)">查看全部归档 →</a></p></div></div>
</body></html>"""


def daily_redirect(bundle: dict) -> str:
    return _redirect("最新快报", "daily", bundle.get("latest_day"), "每日快报", "daily")


def weekly_redirect(bundle: dict) -> str:
    return _redirect("最新周报", "weekly", bundle.get("latest_week"), "每周周报", "weekly")


# ---------------------------------------------------------------------------
# 全站搜索索引（给 JSON 消费者 / 后续全局搜索用）
# ---------------------------------------------------------------------------

def search_index(bundle: dict, ins: dict) -> dict:
    """扁平索引：规律 / 赛道 / 日报 / 周报统一成可子串匹配的条目。

    页内 chips 与关键词筛选由 app.js 直接读 DOM，不依赖这份文件；
    它主要用于外部工具、订阅方或以后接入的全站搜索框。
    """
    entries: list[dict] = []

    def q(*parts) -> str:
        return " ".join(str(p) for p in parts if p).lower()

    for it in ins["items"]:
        entries.append({
            "id": f"insight-{it['rank']}", "type": "insight",
            "kind": it["kind"], "kind_label": it["kind_label"],
            "title": it["title"], "summary": it["why"], "action": it["action"],
            "metric": it["metric"], "metric_label": it["metric_label"],
            "score": it["score"], "confidence": it["confidence"],
            "tags": it["tags"], "periods": it["periods"],
            "url": "archive.html#insight-box",
            "q": q(it["title"], it["why"], it["action"], it["kind_label"],
                   " ".join(it["tags"]), " ".join(it["evidence"]), " ".join(it["periods"])),
        })
    for r in ins["track_rows"]:
        entries.append({
            "id": f"track-{r['rank']}", "type": "track",
            "title": r["track"], "summary": r["verdict"],
            "score": r["score"], "hit": r["hit"], "supply": r["supply"],
            "tier": r["tier"], "direction": r["direction"],
            "url": "index.html",
            "q": q(r["track"], r["verdict"], r["direction"], r["tier"]),
        })
    for k, d in bundle["days"].items():
        brief = ins["day_briefs"].get(k, "")
        kind = "完整快报" if d.get("complete") else "轻量快照"
        entries.append({
            "id": f"day-{k}", "type": "day", "date": k, "week": d.get("week"),
            "title": f"{k} 每日快报", "summary": brief, "kind": kind,
            "complete": bool(d.get("complete")), "count": d.get("count"),
            "url": f"daily/{k}.html",
            "q": q(k, brief, kind, d.get("week"), " ".join(list(d.get("category_map", {}))[:6])),
        })
    for k, w in bundle["weeks"].items():
        brief = ins["week_briefs"].get(k, "")
        entries.append({
            "id": f"week-{k}", "type": "week", "week": k,
            "title": f"{k} 每周周报", "summary": brief,
            "start": w["start"], "end": w["end"], "coverage": w["coverage"],
            "url": f"weekly/{k}.html",
            "q": q(k, brief, w["start"], w["end"]),
        })

    for k, d in bundle["days"].items():
        for side, label in (("good", "成功案例"), ("bad", "失败案例")):
            for j, x in enumerate(d.get("cases", {}).get(side, [])):
                entries.append({
                    "id": f"case-{k}-{side}-{j}", "type": "case", "side": side,
                    "title": x["name"], "summary": x["verdict"],
                    "lesson": x["lesson"], "track": x["track"], "date": k,
                    "period_label": x["period_label"], "off_period": x["off_period"],
                    "url": f"daily/{k}.html",
                    "q": q(x["name"], x["verdict"], x["lesson"], x["track"],
                           label, " ".join(x["tags"]), k, x["period_label"]),
                })
    for k, w in bundle["weeks"].items():
        for side, label in (("good", "成功案例"), ("bad", "失败案例")):
            for j, x in enumerate(w.get("cases", {}).get(side, [])):
                entries.append({
                    "id": f"wcase-{k}-{side}-{j}", "type": "case", "side": side,
                    "title": x["name"], "summary": x["verdict"],
                    "lesson": x["lesson"], "track": x["track"],
                    "date": x.get("date"), "week": k,
                    "period_label": x["period_label"], "off_period": x["off_period"],
                    "url": f"weekly/{k}.html",
                    "q": q(x["name"], x["verdict"], x["lesson"], x["track"],
                           label, " ".join(x["tags"]), k, x["period_label"]),
                })

    by_type: dict[str, int] = {}
    for x in entries:
        by_type[x["type"]] = by_type.get(x["type"], 0) + 1
    return {
        "generated_at": bundle.get("generated_at"),
        "total": len(entries), "by_type": by_type,
        "hint": "q 是小写拼接文本，做子串匹配即可；url 相对站点根目录。页内筛选由 assets/app.js 读 DOM 完成。",
        "entries": entries,
    }


# ---------------------------------------------------------------------------
# 构建
# ---------------------------------------------------------------------------

def build_site(bundle: dict, status: dict, out_dir: str | Path,
               insights: dict | None = None) -> Path:
    ins = insights if insights is not None else INS.build_insights(bundle)
    root = Path(out_dir)
    (root / "assets").mkdir(parents=True, exist_ok=True)
    for sub in ("daily", "weekly", "api"):
        (root / sub).mkdir(exist_ok=True)
    (root / "assets" / "style.css").write_text(CSS, encoding="utf-8")
    (root / "assets" / "app.js").write_text(JS, encoding="utf-8")

    for f in (root / "daily").glob("*.html"):
        if f.stem not in bundle["days"]:
            f.unlink()
    for f in (root / "weekly").glob("*.html"):
        if f.stem not in bundle["weeks"]:
            f.unlink()

    pages = {
        "index.html": index_page(bundle, status, ins),
        "daily.html": daily_redirect(bundle),
        "weekly.html": weekly_redirect(bundle),
        "archive.html": archive_page(bundle, ins),
        "about.html": about_page(bundle, status, ins),
    }
    for name, content in pages.items():
        (root / name).write_text(content, encoding="utf-8")
    for k in bundle["days"]:
        (root / "daily" / f"{k}.html").write_text(daily_page(k, bundle, ins), encoding="utf-8")
    for k in bundle["weeks"]:
        (root / "weekly" / f"{k}.html").write_text(weekly_page(k, bundle, ins), encoding="utf-8")

    def case_brief(x: dict) -> dict:
        return {"name": x["name"], "verdict": x["verdict"], "track": x["track"],
                "heat": x["heat"], "heat_text": x.get("heat_text"),
                "rating": x["rating"], "rank": x["rank"],
                "off_period": x["off_period"], "period_label": x["period_label"],
                "source_label": x["source_label"], "url": x["url"],
                "verified": x.get("verified", False)}

    def case_pack(v: dict) -> dict:
        c = v.get("cases", {})
        return {"good": [case_brief(x) for x in c.get("good", [])],
                "bad": [case_brief(x) for x in c.get("bad", [])],
                "has_heat": c.get("has_heat"),
                "off_period_count": c.get("off_period_count"),
                "method": c.get("method"), "coverage_note": c.get("coverage_note")}

    def source_pack(v: dict) -> list[dict]:
        s = v.get("source_pages", {})
        return [{"label": p["label"], "url": p["url"], "kind": p["kind"],
                 "records": p["records"], "pages": p["pages"], "note": p["note"]}
                for p in s.get("pages", [])]

    api = {
        "latest.json": {
            "site": SITE_NAME, "generated_at": bundle.get("generated_at"),
            "latest_day": bundle.get("latest_day"), "latest_week": bundle.get("latest_week"),
            "daily": bundle["days"].get(bundle.get("latest_day")),
            "weekly": bundle["weeks"].get(bundle.get("latest_week")),
            "headline": ins.get("headline", ""),
            "lead": ins["day_briefs"].get(bundle.get("latest_day")),
            "top_insights": ins["items"][:3],
            "source_catalog": bundle.get("source_catalog"),
            "case_method": bundle.get("case_method"),
            "headline_examples": ins.get("headline_examples", []),
            "verified_games": bundle.get("verified_games", []),
            "verified_meta": bundle.get("verified_meta", {}),
        },
        "days.json": {k: {"date": k, "complete": v.get("complete"), "count": v.get("count"),
                          "stats": v.get("stats"), "signals": v.get("signals"),
                          "brief": ins["day_briefs"].get(k),
                          "cases": case_pack(v), "sources": source_pack(v)}
                      for k, v in bundle["days"].items()},
        "weeks.json": {k: {"week": k, "start": v["start"], "end": v["end"],
                           "coverage": v["coverage"], "summary": v["summary"],
                           "top_tracks": [t["track"] for t in v["tracks"][:3]],
                           "signals": v["signals"], "brief": ins["week_briefs"].get(k),
                           "cases": case_pack(v), "sources": source_pack(v)}
                      for k, v in bundle["weeks"].items()},
        "insights.json": ins,
        "search.json": search_index(bundle, ins),
        "status.json": {**status, "generated_at": bundle.get("generated_at")},
    }
    for name, obj in api.items():
        (root / "api" / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return root
