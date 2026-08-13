"""
Generate the project report HTML from the live database.

Run:  python -m docs.generate_report   (or: python docs/generate_report.py)
Output: docs/progress/progress.html
"""

import os
import sys
from datetime import date

# ensure the project root is importable regardless of how this is invoked
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from db.connection import get_session

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "progress", "progress.html")

TEST_COUNT = 62  # from `python -m unittest discover tests`


def _q(s, sql):
    return s.execute(text(sql)).scalar()


def collect() -> dict:
    with get_session() as s:
        stats = {
            "players": _q(s, "SELECT count(*) FROM players"),
            "clubs": _q(s, "SELECT count(*) FROM clubs"),
            "metric_provenance": _q(s, "SELECT count(*) FROM metric_provenance"),
            "distinct_metrics": _q(s, "SELECT count(DISTINCT metric_name) FROM metric_provenance"),
            "derived_stats": _q(s, "SELECT count(*) FROM derived_stats"),
            "rated_players": _q(s, "SELECT count(*) FROM player_dimension_scores"),
            "formal_players": _q(s, "SELECT count(*) FROM player_dimension_scores WHERE data_coverage >= 0.6"),
            "fm_attributes": _q(s, "SELECT count(*) FROM fm_attributes"),
            "sofifa_attributes": _q(s, "SELECT count(*) FROM sofifa_attributes"),
            "metric_conflicts": _q(s, "SELECT count(*) FROM metric_conflicts"),
            "data_quality": _q(s, "SELECT count(*) FROM data_quality"),
        }
        providers = [
            {"name": r.name, "status": r.status, "priority": r.priority,
             "enabled": r.enabled, "type": r.type}
            for r in s.execute(text(
                "SELECT name, status, priority, enabled, type FROM provider_registry ORDER BY priority, name"
            ))
        ]
    return stats, providers


def _badge(status):
    cls = {"ACTIVE": "good", "DEGRADED": "warn"}.get(status, "bad")
    return f'<span class="badge {cls}">{status}</span>'


def render(stats: dict, providers: list) -> str:
    p = providers
    prov_rows = "\n".join(
        f"<tr><td>{x['name']}</td><td>{_badge(x['status'])}</td>"
        f"<td>{x['type']}</td><td>{x['priority']}</td>"
        f"<td>{'✓' if x['enabled'] else '✗'}</td></tr>"
        for x in p
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Football Player Intelligence Platform — 项目报告</title>
<style>
:root {{
  --page:#0d0d0d; --surface:#1a1a19; --border:#2c2c2a;
  --text:#ffffff; --secondary:#c3c2b7; --muted:#898781; --accent:#3987e5;
  --good:#0ca30c; --warn:#fab219; --bad:#d03b3b;
}}
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family:system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
  background:var(--page); color:var(--text); line-height:1.6; }}
.container {{ max-width:1080px; margin:0 auto; padding:32px 20px 80px; }}
header {{ text-align:center; padding:28px 0 20px; border-bottom:1px solid var(--border); margin-bottom:24px; }}
header h1 {{ font-size:26px; }} header h1 span {{ color:var(--accent); }}
header p {{ color:var(--secondary); font-size:13px; margin-top:6px; }}
h2 {{ font-size:18px; margin:32px 0 14px; padding-left:10px; border-left:3px solid var(--accent); }}
.grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(140px,1fr)); gap:12px; }}
.stat {{ background:var(--surface); border:1px solid var(--border); border-radius:8px; padding:16px; }}
.stat .v {{ font-size:26px; font-weight:700; }} .stat .k {{ font-size:12px; color:var(--muted); margin-top:2px; }}
table {{ width:100%; border-collapse:collapse; font-size:13px; background:var(--surface);
  border:1px solid var(--border); border-radius:8px; overflow:hidden; }}
th,td {{ padding:9px 12px; text-align:left; border-bottom:1px solid var(--border); }}
th {{ color:var(--secondary); font-weight:600; background:rgba(255,255,255,0.03); }}
tr:last-child td {{ border-bottom:none; }}
.badge {{ display:inline-block; padding:2px 10px; border-radius:10px; font-size:11px; font-weight:600; }}
.badge.good {{ background:rgba(12,163,12,0.15); color:var(--good); }}
.badge.warn {{ background:rgba(250,178,25,0.15); color:var(--warn); }}
.badge.bad {{ background:rgba(208,59,59,0.15); color:var(--bad); }}
.check {{ list-style:none; }} .check li {{ padding:5px 0; font-size:14px; }}
.check li::before {{ content:"✅ "; }}
.arch {{ background:var(--surface); border:1px solid var(--border); border-radius:8px;
  padding:18px; font-family:ui-monospace,Consolas,monospace; font-size:12px; color:var(--secondary);
  white-space:pre; overflow-x:auto; line-height:1.7; }}
.note {{ background:rgba(250,178,25,0.08); border:1px solid rgba(250,178,25,0.3);
  border-radius:8px; padding:14px; font-size:13px; color:var(--secondary); margin-top:14px; }}
code {{ background:var(--surface); border:1px solid var(--border); padding:1px 6px;
  border-radius:4px; font-size:12px; color:var(--accent); }}
footer {{ text-align:center; color:var(--muted); font-size:11px; margin-top:48px; }}
</style>
</head>
<body>
<div class="container">
<header>
  <h1>⚽ Football Player <span>Intelligence</span> Platform</h1>
  <p>可追溯 · 可扩展 · 可验证 · 位置相关 · 多模型融合的球员能力数据库 · {date.today()}</p>
</header>

<h2>核心数据</h2>
<div class="grid">
  <div class="stat"><div class="v">{stats['players']}</div><div class="k">球员</div></div>
  <div class="stat"><div class="v">{stats['metric_provenance']}</div><div class="k">指标溯源行</div></div>
  <div class="stat"><div class="v">{stats['distinct_metrics']}</div><div class="k">指标种类</div></div>
  <div class="stat"><div class="v">{stats['rated_players']}</div><div class="k">已评分球员</div></div>
  <div class="stat"><div class="v">{stats['formal_players']}</div><div class="k">正式评分(≥60%覆盖)</div></div>
  <div class="stat"><div class="v">{stats['derived_stats']}</div><div class="k">衍生百分位</div></div>
  <div class="stat"><div class="v">{stats['metric_conflicts']}</div><div class="k">源冲突</div></div>
  <div class="stat"><div class="v">{TEST_COUNT}</div><div class="k">单元测试</div></div>
</div>

<h2>分层架构</h2>
<div class="arch">Provider Layer (FPL/StatsBomb/FBref/FotMob/SofaScore/FM/Sofifa)
  → Raw Data Layer (raw_stats, content_hash 增量)
  → Identity Resolution (player_identity_map)
  → Canonical Metrics (metric_provenance 长表 + 血缘)
  → Canonical Mapper (源优先级 + 冲突检测)
  → Rating Engine (Performance / Ability / Potential)
  → Market Value (10 项输入 × 多乘数)
  → API → Frontend (Vue 3 + ECharts)</div>

<h2>三套评分模型</h2>
<table>
  <tr><th>评分</th><th>定义</th><th>权重</th></tr>
  <tr><td><b>Performance</b></td><td>仅现实比赛统计（8 维度位置加权）</td><td>config/position_weights.json</td></tr>
  <tr><td><b>Ability</b></td><td>Performance 0.5 + 游戏能力(FM 0.6/Sofifa 0.4) 0.5</td><td>config/rating_model.json</td></tr>
  <tr><td><b>Potential</b></td><td>游戏潜力 0.6 + 表现轨迹 0.4 × 年龄曲线</td><td>config/rating_model.json</td></tr>
</table>

<h2>数据源</h2>
<table>
  <tr><th>数据源</th><th>状态</th><th>类型</th><th>优先级</th><th>启用</th></tr>
  {prov_rows}
</table>

<h2>阶段进度</h2>
<ul class="check">
  <li>Phase 1–9：审计 / Schema / Provider 框架 / Adapter / Canonical Mapper / 评分切源</li>
  <li>Phase 10：FM + Sofifa 集成（ability/potential）</li>
  <li>Phase 11：身价模型独立（10 项输入）</li>
  <li>Phase 12：API 扩展（11+ 端点）</li>
  <li>Phase 13：前端（列表 / 详情 / 三雷达 / 健康面板）</li>
  <li>Phase 14：调度 / 健康面板</li>
  <li>Phase 15：测试（Provider 独立性 / 缺失 / 冲突 / 恢复 / 身份+身价）</li>
  <li>A1–A6：Provider Registry 优先级 · FM/Sofifa 权重 · 表重命名 · 60% 正式门槛</li>
  <li>B1–B3：身价补全 · 前端趋势/质量/对比 · derived_stats/版本化 · D 测试补充</li>
</ul>

<h2>关键 API</h2>
<table>
  <tr><th>端点</th><th>说明</th></tr>
  <tr><td><code>GET /ratings</code></td><td>球员列表（搜索/国籍/年龄过滤，goals/xg 等排序，is_formal）</td></tr>
  <tr><td><code>GET /players/:id</code></td><td>详情（外部 ID / 历史 / 统计 / 估值）</td></tr>
  <tr><td><code>GET /players/:id/ratings|radar|history</code></td><td>三评分 / 雷达 / 赛季趋势</td></tr>
  <tr><td><code>GET /players/:id/attributes/fm|sofifa</code></td><td>FM/Sofifa 属性（含 0-100 归一化）</td></tr>
  <tr><td><code>GET /players/:id/metrics|sources|market-value</code></td><td>解析指标 / 血缘 / 身价</td></tr>
  <tr><td><code>GET /providers|/providers/health</code></td><td>数据源注册表 / 健康</td></tr>
</table>

<div class="note">
  ⚠️ <b>正式评分门槛（60%）</b>：当前最大数据覆盖率 44.7%，无球员达标 —— 因 DRIBBLING/PROGRESSION/
  PRESSING_PROXY/AERIAL 四个维度缺当赛季来源（FBref Cloudflare / SofaScore 403 / FotMob 404）。
  等数据源解锁后自动生效。详见 <code>docs/progress/TODO.md</code>。
</div>

<h2>运行</h2>
<div class="arch">python -m db.migrate
python -m rating.pipeline --season "2025/26"
python -m unittest discover tests
uvicorn api.main:app --host 127.0.0.1 --port 8000</div>

<footer>Football Player Intelligence Platform · 生成于 {date.today()} · 数据实时查询自 PostgreSQL</footer>
</div>
</body>
</html>"""


def main():
    stats, providers = collect()
    html = render(stats, providers)
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Generated: {OUT_PATH} ({len(html):,} bytes)")
    print(f"  players={stats['players']} metrics={stats['metric_provenance']} "
          f"rated={stats['rated_players']} providers={len(providers)}")


if __name__ == "__main__":
    main()
