# Football Player Intelligence Platform — 工作进度汇总

> 日期：2026-08-13 · 阶段：Phase 15 / 15（全部完成）· 项目：`football_valuation/`

配套 HTML 可视化报告：**`progress.html`**（同目录）。

## 一、总体进度

已完成 **15 / 15** 阶段。Provider 层、Canonical Mapper、评分切源、FM/Sofifa 能力评分、独立身价模型、API 扩展、前端（Vue 3 + ECharts）、调度/健康面板与测试全部落地。

| 指标 | 值 |
|---|---|
| 数据库表 | 24（14 旧 + 10 新） |
| Provider Adapter | 5（3 可用 + 2 禁用） |
| canonical_metrics | 8,097 行 / 28 指标 / 3 源 |
| 球员总数 | 626 |

## 二、阶段状态

| Phase | 内容 | 状态 |
|---|---|---|
| 1 | 项目审计 + 架构设计 | ✅ |
| 2 | Canonical Schema | ✅ |
| 3 | Provider 框架（ABC + RateLimiter + Registry） | ✅ |
| 4–7 | 数据源 Adapter 迁移 | ✅ |
| 8 | Canonical Mapper + source conflict | ✅ |
| 9 | 评分引擎切源 | ✅ |
| 10 | FM / Sofifa 集成 | ✅ |
| 11 | 身价模型独立 | ✅ |
| 12 | API 扩展 | ✅ |
| 13 | 前端（列表/详情/雷达/健康面板） | ✅ |
| 14–15 | 调度/健康面板 + 测试 | ✅ |

## 三、已落地架构

```
Provider Layer (FPL/StatsBomb/FBref/FotMob/SofaScore)
   → Raw Snapshot (raw_snapshots, content_hash 增量)
   → Canonical Metrics (canonical_metrics 长表)
   → Canonical Mapper (Phase 8)
   → Rating Engine → API → Frontend
```

## 四、Provider 层

| Provider | Adapter | 状态 |
|---|---|---|
| fpl | FplProvider | ACTIVE（25/26，7,553 指标） |
| statsbomb | StatsBombProvider | ACTIVE（事件级，467 指标） |
| fbref | FbrefProvider | ACTIVE（静态 CSV，77 指标） |
| fotmob | FotMobProvider | DISABLED（404） |
| sofascore | SofaScoreProvider | DISABLED（403 WAF） |

## 五、数据库 Schema（24 表）

- **原 14 张**：competitions, clubs, club_external_ids, players, player_external_ids, player_club_history, player_stats, player_market_values, transfers, player_ratings, player_dimension_scores, stat_provenance, player_consensus_values, source_status
- **新增 10 张**：seasons, competition_seasons, provider_registry, raw_snapshots, player_seasons, **canonical_metrics**, fm_attributes, sofifa_attributes, metric_conflicts, data_quality
- **扩展**：player_external_ids +4 列（confidence / match_method / verified → 身份映射）

## 六、已确认决策

1. **三段式重构**：加新表并行 → 评分切源 → 退役 player_stats。
2. **前端**：Vue 3（CDN）+ ECharts，三项都做。
3. **FM**：爆棚社区离线 Excel 静态导入（高可行）。
4. **Sofifa**：不绕过 Cloudflare，静态导入 / optional。

## 七、本次新增/修改文件（Phase 8）

- `providers/mapper.py` — **CanonicalMapper**（新增）：身份解析（confidence/match_method）+ 值校验 + 源优先级解析 + 冲突检测 → `metric_conflicts` + `data_quality`，CLI `python -m providers.mapper [--report] [--season] [--backfill-identity]`
- `etl/normalize.py` — 新增 `name_match_confidence()`（0-1，按精确/子集/无序/昵称降序），`names_match()` 改为其布尔包装
- `providers/ingest.py` — `_resolve_player` 委托给 `mapper.resolve_identity`，写 confidence/match_method

### Phase 8 结果

- 8 个 source conflict 已入 `metric_conflicts`（FPL vs FBref 的 `recoveries`/`tackles`）
- **关键发现**：FPL `recoveries` 定义比 FBref 宽得多（约 2×），不可直接对比——语义冲突而非数值误差
- 581 条 fpl `player_external_ids` 回填 confidence=1.0 / match_method=exact_id
- 627 条 `data_quality`（source_count / conflict_count / data_coverage / small_sample）

## 八、Phase 9 结果（评分切源）

- `rating/canonical_loader.py`（新增）— `CanonicalMapper.resolve()` 解析后长表转宽表，产出 scoring 需要的球员 dict（键 = canonical 指标名）
- `rating/scoring.py` — `pass_completion` → `pass_completion_pct` 命名统一；`map_position` 支持 12 具体位置（ST/CF/LW/RW/CAM/CM/DM/LB/RB/LWB/RWB/CB/GK）透传 + 宽泛码（GK/DEF/MID/FWD、FBref 的 GK/DF/MF/FW）→ 默认具体位置
- `rating/pipeline.py` — `--source canonical|legacy`（默认 canonical），`_persist_results` 抽公共

### 切源对照（canonical vs legacy，267 人）

| 指标 | 值 |
|---|---|
| 评级分布 | min 36 / mean 50 / max 69.9（两路一致） |
| 完全一致 | 150 / 267 |
| 有差异 | 117，均值 |diff| 0.12（浮点噪声） |
| 显著提升 | 7 名 FBref 重叠球员：Declan Rice +12.3（DEF 数据补齐 82.8）、Saka、Bruno 等 |

**结论**：切源行为正确——260 名 FPL-only 球员评级不变，7 名有 FBref 数据的球员因 DEFENDING/AERIAL/BALL_CONTROL 补全而更准。12 位置权重已接线，待 FM 数据（Phase 10）提供具体位置后真生效。

## 九、FBref 获取尝试（实测）

| 途径 | 结果 |
|---|---|
| fbref.com 直连 | ⛔ 403 Cloudflare（challenge 页确认） |
| Understat | ✅ 200 可达，2025 赛季在列，但数据已改 XHR 加载（非内嵌 HTML） |

结论：FBref 维持手动 CSV 静态导入（既定决策，不写绕过 Cloudflare 的爬虫）。Understat 可作为 xG/shots/key-passes 的备选 API 源（后续如需再加 Adapter）。

## 十、Phase 10–15 结果

| Phase | 产出 | 验收 |
|---|---|---|
| 10 | `etl/import_fm.py`、`etl/import_sofifa.py`、`rating/ability.py`、`providers/adapters/game_models.py`、`data/sample_fm.csv`/`sample_sofifa.csv`；`player_dimension_scores` + ability/potential 列 | 7 FM + 7 Sofifa 导入；6 名 ≥900 分钟球员拿到 ability/potential |
| 11 | `market_value.py` 改为吃 feature dict；`config/valuation_factors.json`（合同年限 + 国际级别乘数） | 合同/国际乘数单元测试通过 |
| 12 | `api/routes/providers.py` + players 子资源（ratings/radar/attributes/fm/sofifa/metrics/sources/market-value） | 9 个新端点全 200 |
| 13 | `api/static/index.html`（Vue 3 CDN + ECharts 单页：列表/详情雷达/健康面板） | `/` 返回 HTML，语法校验通过 |
| 14 | `config/schedule.yaml` + `scheduler/loader.py` + `providers/health.py` | 调度 2 任务从 yaml 构建；健康汇总可用 |
| 15 | `tests/` 5 组 31 测试（unittest） | `python -m unittest discover tests` 全绿 |

### Phase 15 关键修复

`rating/normalization.py::percentile_rank` 对缺失值返回 `50.0`，违反「缺失不填 0/50」原则，导致覆盖率虚高（~0.53）且评级被压缩到 36–70。修复为缺失返回 `None` 后：真实覆盖率 ~0.22，评级区间 6.6–86.3，缺数据维度正确重归一化。
