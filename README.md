# TapTap 制造 · 选品雷达 · GitHub 部署包

一个**每天出快报、每周出周报**的静态站点，并把多期数据里反复出现的选品规律直接摆在首页。纯静态、零外部 CDN 依赖，可直接托管在 GitHub Pages。

> 解压得到 `taptap-maker-radar-github/`，**这个目录本身就是仓库根目录**：进入它执行 `git init` 并推送里面的内容即可，不要再在外面套一层目录。

---

## 一、最快上线（不需要配置 Actions）

> **不想敲命令？** 用 [GitHub Desktop](https://desktop.github.com/) 全程点鼠标：装好后选 `File → Add Local Repository`，指向解压出来的 `taptap-maker-radar-github/`，再点 `Publish repository`。隐藏文件（`.github/`、`.nojekyll`）会一并提交。GitHub 网页端的「拖拽上传」常会漏掉以点开头的文件，**不推荐**用于这个包。

```bash
cd taptap-maker-radar-github
git init
git add .
git commit -m "init: TapTap 制造选品雷达"
git remote add origin https://github.com/YOUR_NAME/YOUR_REPO.git
git push -u origin main
```

然后在 GitHub 仓库里：**Settings → Pages → Build and deployment → Source 选 `Deploy from a branch` → Branch 选 `main`、目录选 `/docs` → Save**。等 1~2 分钟，访问：

```
https://YOUR_NAME.github.io/YOUR_REPO/
```

> **为什么发布目录是 `docs/` 而不是 `site/`**：GitHub Pages 从分支部署时只支持仓库根目录或 `/docs`，而生成器固定输出到 `site/`。`tools/sync_docs.py` 负责把 `site/` 同步成 `docs/`；`site/` 已加入 `.gitignore`，不需要提交。
>
> 站点全部使用相对路径，放在项目子路径 `/YOUR_REPO/` 下也能正常加载；`docs/.nojekyll` 用于禁用 Jekyll。若仓库名是 `YOUR_NAME.github.io`（用户主页），访问路径为根 `/`，同样可用。

---

## 二、自动日更（可选）

`.github/workflows/daily.yml` 已内置，推送后即可用。

| 触发 | UTC cron | 北京时间 | 动作 |
| --- | --- | --- | --- |
| 每天 | `0 1 * * *` | 09:00 | 采集 + 重建 + 发布当日快报 |
| 每周一 | `30 1 * * 1` | 09:30 | 同上，并顺带生成 ISO 周报 |
| 手动 | Actions → Run workflow | — | 可勾 `force_publish` 强制刷新 |

流水线：`tick --force --fetch`（在线采集，失败自动降级）→ 重建日报/周报/规律 → `sync_docs.py` 同步 `docs/` → **仅当 `data/days/` 出现新数据时才提交**。

这样保证：没有新数据的日子**不会生成空白日报，也不会刷新页面**。`GITHUB_TOKEN` 的推送不会触发新的 workflow，不会形成循环。

> ⚠️ GitHub 有个容易踩的坑：**用 `GITHUB_TOKEN` 推送的提交不会自动触发 GitHub Pages 重新构建**。因此 workflow 在推送成功后会主动调用一次 Pages 构建接口（需要 `pages: write`，已在工作流里声明）。日志出现「✓ 已请求 GitHub Pages 重新构建」即正常；若返回非 2xx，通常是 Pages 尚未启用或权限不足，启用后在 Actions 里手动重跑一次即可。

启用前做两件事：

1. **Settings → Actions → General → Workflow permissions** 勾选 **Read and write permissions**（需要 `contents: write` 提交 `docs/`、`pages: write` 请求重新构建，两者已在 workflow 的 `permissions` 中声明）。
2. 若默认分支不是 `main`，把 workflow 放到默认分支，Pages 也选该分支 —— `schedule` 只在默认分支生效。

可选：在线采集常被 TapTap WAF 以 **405** 拦截。如遇此情况，可在 **Settings → Secrets → Actions** 添加 `RADAR_PROXY`（如 `http://host:port`）指向自己的合规代理。**不要配置登录 Cookie** —— 本工具只读取公开可访问数据，不绕过鉴权。

---

## 三、目录结构

| 路径 | 作用 | 是否提交 |
| --- | --- | --- |
| `run.py` | 命令行入口（build / tick / daily / weekly / insights / serve …） | ✅ |
| `radar/` | 采集、解析、分析、日报周报、规律挖掘、站点生成 | ✅ |
| `data/base.json` | 人工核对的标杆作品与官方口径证据 | ✅ |
| `data/raw/` | TapTap 公开页面与制造频道每日快报的真实快照 | ✅ |
| `data/snapshot.json`、`data/analysis.json` | 标准记录快照与一次性分析结果 | ✅ |
| `data/days/*.json` | 按统计日切片归档，**自动日更的增量来源** | ✅ |
| `docs/` | GitHub Pages 发布目录（当前站点成品） | ✅ |
| `tools/sync_docs.py` | 把 `site/` 同步为 `docs/`，清理过期页面 | ✅ |
| `.github/workflows/daily.yml` | 定时采集、重建、提交 | ✅ |
| `requirements.txt` | `requests` + `beautifulsoup4` | ✅ |
| `site/`、`data/state.json`、`data/bundle.json` 等 | 本地运行 / CI 重建的中间产物 | ❌ 已忽略 |

---

## 四、本地开发与预览

```bash
pip install -r requirements.txt

python3 run.py build              # 重建 site/
python3 tools/sync_docs.py        # 同步到 docs/（改完记得一起提交）
python3 run.py serve --port 8000  # 本地预览 site/，含后台调度
```

常用命令：

| 命令 | 用途 |
| --- | --- |
| `python3 run.py status` | 归档、规律、调度与在线采集状态 |
| `python3 run.py insights --kind 机会` | 不翻网页，终端直接看跨期规律 |
| `python3 run.py insights --json` | 导出规律 JSON |
| `python3 run.py daily --date 2026-08-27` | 查看指定日快报 |
| `python3 run.py weekly --week 2026-W35` | 查看指定周周报 |
| `python3 run.py tick --fetch` | 手动跑一次调度检查 |
| `python3 run.py refresh --days 7` | 在线抓一次并重建（失败回退内置快照） |
| `python3 run.py ingest --file my.csv --date 2026-12-06` | 导入自有样本并重建 |

---

## 五、接入自己的数据

最稳妥的方式是用 CSV 增量导入，然后把 `data/days/` 和 `docs/` 一起提交：

```bash
python3 run.py ingest --file my_games.csv --date 2026-12-06
python3 tools/sync_docs.py
git add data/days docs && git commit -m "data: 导入 12-06 样本" && git push
```

CSV 列：`name,tags,rating,heat,comments,date,source`。也可以把含 `{"records": [...]}` 的 JSON 喂给 `--file`。记录按 `id + 名称` 去重，重复导入不会制造重复记录或空日期。

> 修改 `data/raw/` 或 `data/base.json` 后，建议手动在 Actions 里 Run workflow 一次（勾选 `force_publish`），或在本地执行 `build` + `sync_docs.py` 后推送。

---

## 六、数据口径与合规

- 内置真实快照：**191 条标准记录 / 10 个统计日 / 5 期周报 / 7 个赛道 / 11 条跨期规律**。
- 只有 **2 个统计日（2026-08-16、2026-08-27）含热度口径**，流量类结论以这两天为准；其余为轻量快照，仅用于看标签迁移与评分，首页与关于页均已标注。
- 机会分核心假设是「**供给多 ≠ 回报高**」：单位供给回报 28%、头部命中效率 22%、需求强度 16%、蓝海度 14%、真实参与 10%、AI 制造适配度 10%。
- **合规**：只读取公开可访问数据（站内 webapiv2 榜单、榜单页、制造标签页、游戏日历、社区每日快报），低频 + 缓存，不绕过登录与鉴权，不抓取用户隐私；以平台服务条款与 `robots.txt` 为准。
- 热度是平台曝光量，**不是**真实玩家数；每日快报只覆盖当日首发新品，不含长尾老作品。
- **具体游戏案例只来自 `data/verified_games.json`**：逐页核对 TapTap 作品详情页，作品页未显示评分时留空，不沿用榜单 / 快报的评分；连写快报只用于统计，名称切分不可靠时不点名。
- 每条洞察与方向建议至少挂 1 个已核实作品例证；新增例证只需往档案追加一条（含 `app_id` / `name` / `url` / `heat` / `tags` 等作品页实际字段），重建后全站自动生效。
- 游戏名称、评分、热度等数据的权利归原平台所有，本项目仅用于选品研究。

---

## 七、常见问题

| 现象 | 处理 |
| --- | --- |
| 页面 404 或样式全丢 | Pages 目录选成了根目录，改成 **`main` / `/docs`**；推送后等 1~2 分钟 |
| 站点一直不更新 | 在线采集被 WAF 405 拦截且无新数据 → 这是设计行为。看 Actions 日志里是否打印「没有新数据」 |
| 页面显示「在线采集未成功 / 未启用」 | 正常。沙箱与 Actions 出口 IP 常被 WAF 拦截，不影响已归档数据 |
| 自定义域名 | 把域名写入 `docs/CNAME`（同步脚本会保留它），并在 Pages 的 Custom domain 里填写 |
| 仓库里 `docs/` 更新了，线上页面却没变 | 看 Actions 日志是否有「✓ 已请求 GitHub Pages 重新构建」；没有就确认 Pages 已启用、权限为 Read and write，再手动 Run workflow |
| 想强制刷新页面 | Actions → Run workflow → 勾 `force_publish` |
| 旧日报页面残留 | `tools/sync_docs.py` 会删除 `docs/` 中已不在归档里的过期页面 |

---

## 八、许可

代码可自由用于个人研究与内部选品。站点内引用的 TapTap 公开数据请遵守目标平台的服务条款，勿用于高频抓取或商业转售。
