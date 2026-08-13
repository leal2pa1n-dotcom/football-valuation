# Football Player Intelligence Platform — 项目审计与架构设计（第一轮）

> 本文档是「审计 + 架构设计」阶段的产出。**尚未开始重构**。
> 目标：把现有项目从「多源数据 + 评分模型」升级为「Provider 可替换、Canonical Metrics 为核心、可解释、带 FM/Sofifa 融合、可视化」的完整系统。
> 原则：**增量改造 > 重写**，保持现有可用功能（API、评分、估值、LLM 估值）不回归。

---

## 0. TL;DR

现有项目已经是一个**可运行的评分 + 估值后端**（PostgreSQL + FastAPI + 14 张表 + 100 字段评分配置 + 8 维评分 + LLM 估值），但架构上是「**每个 ETL 直写一张扁平 `player_stats` 表**」，而不是「**Provider → Raw Snapshot → Canonical Metrics → Rating**」的分层。

与目标规格的核心差距有 5 个：

1. **没有 Provider 接口/Adapter 层** —— 6 个 ETL 脚本各自 fetch、各自解析、各自直写 `player_stats`。
2. **`player_stats` 是扁平反范式表**（约 31 列），混了 raw/派生值、混了多源，评分直接读它的列，没有「按 metric 溯源」。
3. **没有 Raw Snapshot 层** —— 内容哈希只在 `source_status` 里做健康检查，没有按 (source, season, dataset) 的快照/增量同步。
4. **没有 FM / Sofifa 能力模型**，也没有前端、没有 radar、没有 player detail 页。
5. **没有测试、没有 migrations、没有统一 rate limiter、没有 source conflict 处理**。

好消息：**位置权重、100 字段规格、源注册表、源优先级链、覆盖率/置信度、身份映射表（`player_external_ids`）、血缘表（`stat_provenance`）这些骨架已经在了**，只是「配置齐全、执行不到位」——评分引擎没真正读这些配置，血缘表只被 StatsBomb 导入器写、评分不读。

所以迁移策略是：**补齐「Provider 层 + Canonical Metrics 层」，让评分引擎改读 Canonical Metrics；把 FM/Sofifa 当作新 Provider 接入；最后加前端。** 不是推倒重来。

---

## A. 当前项目架构

```
football_valuation/
├── config/            # JSON 配置（已很完善）
│   ├── position_weights.json    # 12位置×8维 + GK 5维权重
│   ├── stat_definitions.json    # 100字段规格 + score_weights
│   ├── positions.json           # broad→specific + roles 分类
│   ├── data_sources.json        # 源注册表(priority/required)
│   ├── metric_sources.json      # 每指标源优先级链(仅覆盖12个metric)
│   ├── league_strength.json / age_curve.json / valuation_model.json
├── db/               # SQLAlchemy models + schema.sql + connection(psycopg3)
├── etl/              # 每个源一个独立导入器（无共享接口）
│   ├── seed_fpl.py            # FPL bootstrap-static → 直写 player_stats
│   ├── import_statsbomb.py    # StatsBomb 事件 → 事件聚合 → 直写 player_stats
│   ├── import_fbref.py        # FBref 手动 CSV → 直写 player_stats
│   ├── runner.py / api_football.py  # API-Football ETL
│   ├── importers.py           # TM/CIES/KPMG 估值 CSV
│   ├── dedup.py / normalize.py / apply_zh_names.py
│   ├── source_manager.py      # 源健康状态机 + Cloudflare 检测 + fallback 链
│   ├── coverage_report.py     # 维度字段覆盖率报告
│   ├── deepseek.py / generate_valuations.py  # LLM 估值
├── rating/           # 评分引擎
│   ├── normalization.py       # per90 + 位置组内百分位
│   ├── scoring.py             # 维度加权 + 权重重归一化 + coverage/confidence
│   ├── pipeline.py            # 编排：加载→评分→写 dimension_scores + model 估值
│   ├── market_value.py        # 幂律 / 训练回归 → 身价
│   ├── metric_resolver.py     # 读 metric_sources.json 解析源优先级
│   └── train_model.py         # log 线性回归训练
├── api/              # FastAPI（players/market-values/clubs/ratings）
├── scheduler/        # APScheduler（daily/weekly）
└── (无前端 / 无 tests / 无 migrations)
```

技术栈：Python 3.14 · FastAPI · SQLAlchemy 2 · PostgreSQL 17 (psycopg3) · httpx · APScheduler · python-dotenv · pandas(可选)。

**分层现状**：`config`(好) → `etl`(直写) → `db`(扁平) → `rating`(读扁平表) → `api`(薄)。缺了规格要求的「Provider 层 / Raw 层 / Canonical 层」。

---

## B. 当前数据源

| Provider | 类型 | 状态 | 用途 | 说明 |
|---|---|---|---|---|
| FPL | 官方 API | ✅ ACTIVE | goals/xg/assists/xa/ICT/recoveries/clearances | 25/26，免费，主源 |
| StatsBomb Open Data | 事件 JSON(CDN) | ✅ ACTIVE | shots/kp/prog/dribbles/aerial/pressure/截球/抢断 | 仅 PL 2015/16 等免费赛事 |
| FBref | HTML/CSV | ⛔ CLOUDFLARE | 5 张表(shooting/passing/defense/possession/misc) | 手动导 CSV 到 data/fbref/ |
| API-Football | 官方 API | ✅ ACTIVE | 免费版仅 2022-2024 | v3.football.api-sports.io |
| DeepSeek V4 Pro | LLM | ✅ ACTIVE | LLM 估值 | deepseek-v4-pro，thinking=disabled + JSON mode |
| SofaScore | 非官方 API | ⛔ 403 WAF | — | 已注册但禁用(optional) |
| FotMob | 非官方 API | ⛔ 404 下线 | — | 已注册但禁用(optional) |
| FM / Sofifa | — | ❌ 未接入 | 能力/潜力 | 规格新增 |

---

## C. 当前数据库结构（14 张表）

```
competitions ──< club_external_ids >── clubs
     │                                    │
     │                         player_club_history
     │                                    │
     └─────< player_stats >────< players >─< player_external_ids
              (扁平~31列)          │
                                   ├─< player_market_values
                                   ├─< player_ratings (旧)
                                   ├─< player_dimension_scores (8维+coverage+confidence)
                                   ├─< stat_provenance (血缘, 仅StatsBomb写)
                                   ├─< transfers
                                   └─< player_consensus_values
source_status (源健康)
```

关键表字段：

- **`player_stats`**（核心，也是问题源头）：每 (player, club, competition, season) 一行，~31 列，直接混了 raw 计数（goals/shots/tackles…）、派生（pass_completion）、ICT 代理（influence/creativity/threat）。**FPL、StatsBomb、FBref、API-Football 四个源都往同一行同一列里写**，最后写入的覆盖前面的，没有按源区分。
- **`player_external_ids`**：已经是好的身份映射雏形（provider + provider_player_id + UNIQUE），但**缺** `confidence / match_method / verified` 字段，且去重靠 `names_match()` 名称匹配（见 dedup.py）。
- **`stat_provenance`**：字段够用（source/source_type/calculation_version/quality/confidence），但只有 `import_statsbomb` 写、**评分引擎不读**。
- **`source_status`**：源健康（status/retry_count/content_hash），是 `provider_registry` 的雏形。
- **`player_dimension_scores`**：8 维 + overall + data_coverage + confidence，已经是规格 §27/§30 的产物表。

---

## D. 当前 API

| 端点 | 说明 | 规格要求 |
|---|---|---|
| GET `/health`, `/` | 健康检查 | ✅ |
| GET `/players` | 列表(搜索/position/club 过滤) | 部分(缺 league/nationality/age/多字段 sort) |
| GET `/players/{id}` | 详情(外部ID/历史/统计/估值) | 部分(缺 ratings/metrics/sources/history/attributes/radar/market-value) |
| GET `/market-values`, `/market-values/history/{id}` | 估值列表/历史 | ✅ |
| GET `/clubs` | 俱乐部 | ✅ |
| GET `/ratings` | 8 维评分列表 | ✅ |

**缺失**：`/players/{id}/ratings|metrics|sources|history|attributes/fm|attributes/sofifa|radar|market-value`、`/providers`、`/providers/health`。

---

## E. 当前前端结构

**无前端。** 纯 API。无雷达图、无球员详情页、无可视化、无 Provider 健康面板。

---

## F. 当前指标体系

- `config/stat_definitions.json` 定义 **100 字段 / 8 维度**（SCORING/CREATING/PROGRESSION/BALL_CONTROL/DRIBBLING/DEFENDING/PRESSING_PROXY/AERIAL）+ GK 5 维。
- 但实际 `player_stats` 只有 **~31 列**，且评分时 `IDEAL_FIELD_TO_AVAILABLE` 桥接把 100 个理想字段映射到 **~18 个可用 key**。
- **位置权重 12 个位置已配置，但评分引擎把 `player.position`（broad：GK/DEF/MID/FWD）经 `BROAD_TO_SPECIFIC` 折叠成 GK/CB/CM/ST 四类**，12 位置的精细权重（CAM/DM/LB/RB/LWB/RWB/CF/LW/RW）实际没被用到。

---

## G. 当前数据覆盖率（实测 2026-08-13）

| 维度 | 字段覆盖率 | 缺口原因 |
|---|---|---|
| DEFENDING | 41% | FPL 有 recoveries/clearances，缺 tackles/int/blocks |
| PRESSING_PROXY | 8% | 仅 StatsBomb 2015/16 有 pressures |
| PROGRESSION | 8% | 仅 StatsBomb 有 prog passes/carries |
| BALL_CONTROL | 8% | 仅 FPL 有 pass_completion(ICT 代理) |
| DRIBBLING | 5% | 仅 StatsBomb 有 take_ons |
| AERIAL | 1% | 仅 StatsBomb 有 aerial |

→ 评分被压缩到 **36–66** 区间。**根因是 25/26 赛季缺 FBref（Cloudflare）**，导致 4 个维度几乎没有当前赛季数据。

---

## H. 当前评分逻辑

```
player_stats(分钟≥900)
  → per90 转换
  → 位置组内百分位(0-100)
  → 每维度 = 可用字段百分位的加权平均(权重重归一化)
  → 跨维度加权(位置权重, 再归一化)
  → overall + data_coverage + confidence(=coverage × 分钟因子)
  → 身价: 幂律 (rating/50)^6 × 年龄曲线 × 联赛强度  或  训练回归
```

已正确实现的规格要点：**缺失不填 0/50**、**权重重归一化**、**覆盖率**、**置信度**、**数据血缘表**、**估值分区 (player,date,provider,type)**。
未实现：**source conflict(§24)**、**metric 级 confidence 分级(§23)**、**percentile 的联赛/位置调整(§28)**、**small_sample 标记(§29)**、**版本化(§48)**。

---

## I. 当前存在的问题（按严重度）

1. **Provider 强耦合**：无 Adapter 接口；每个 ETL 自管 fetch/解析/直写。改一个源要动独立脚本，无法统一限流/快照/回退。
2. **`player_stats` 反范式 + 多源覆盖**：同一列被后写源覆盖，丢失源信息；评分无法回答「这个数字来自哪个源」。
3. **血缘形同虚设**：`stat_provenance` 只有 StatsBomb 写、评分不读；`metric_sources.json` 只覆盖 12 个 metric 且 `metric_resolver` 未接入评分主流程。
4. **无 Raw Snapshot / 增量同步**：`seed_fpl` 每次全删全插（非增量）；无按 dataset 的内容哈希去重。
5. **多联赛/多赛季不通用**：`competition_id=39`、`season="2025/26"` 硬编码/自由文本，无 `seasons`/`competition_seasons` 表。
6. **位置模型未落地**：12 位置权重配置了但折叠成 4 类。
7. **身份解析靠姓名**：`names_match()` 模糊匹配，无 match_method/confidence 记录。
8. **无 FM/Sofifa**、**无前端**、**无 tests**、**无 migrations**、**无统一 rate limiter**（只有 statsbomb 的 `time.sleep(0.2)`）。
9. **身价模型与评分耦合**：`compute_market_value(rating, …)` 直接吃 rating，规格要求独立（§35）。
10. **缺 `data_quality` / `metric_conflicts` 表**（§41/§47）。

---

## J. 与本规格的差距对照（Gap Table）

| 规格章节 | 现状 | 差距 |
|---|---|---|
| §2 分层架构 | 缺 Provider/Raw/Canonical 层 | 🔴 大 |
| §3 Provider Interface | 无 | 🔴 大 |
| §4/§5 Provider 注册表/故障处理 | `source_status` + `source_manager` 已有 70% | 🟡 中（缺 cooldown/rate limiter/last_success_at） |
| §7 多联赛/多赛季 | 仅 PL，season 自由文本 | 🔴 大 |
| §9/§11 同步/增量/快照 | 无 raw_snapshots，无 content_hash 增量 | 🔴 大 |
| §14/§15 Canonical Player + 身份映射 | `players` + `player_external_ids` 已有 80% | 🟡 中（缺 confidence/match_method） |
| §16 Raw Data Layer | 无 | 🔴 大 |
| §17/§18 Canonical Metrics + 血缘 | `player_stats` 近似 + `stat_provenance` | 🔴 大（需重构为长表） |
| §19/§20 100+ 指标/获取分类 | 100 字段 spec 已全 | 🟢 已配置，缺数据 |
| §21/§22/§23 缺失/覆盖率/置信度 | 已实现 | 🟢 基本达成 |
| §24/§25 Source Conflict / Metric 解析 | 无 conflict，resolver 未接入 | 🟡 中 |
| §26/§27 位置模型 | 配置全，执行折叠成 4 类 | 🟡 中 |
| §28/§29 归一化/样本量 | per90+百分位已做，缺联赛/位置调整、small_sample | 🟡 中 |
| §30/§33/§34 评分/能力/潜力 | 仅 performance rating | 🔴 缺 FM/Sofifa 融合 |
| §31/§32 FM/Sofifa 模型 | 无 | 🔴 大 |
| §35 身价模型 | 与 rating 耦合，无 contract/国际级别输入 | 🟡 中 |
| §36/§37/§38 详情页/雷达/可视化 | 无前端 | 🔴 大 |
| §40 API | 缺 9 个端点 | 🟡 中 |
| §41 数据库 | 缺 6 张表 | 🔴 大 |
| §44 Scheduler | 已有 daily/weekly | 🟢 基本达成 |
| §45 Provider 健康面板 | 无 | 🟡 中 |
| §46/§49 独立性/测试 | 无测试 | 🔴 大 |
| §48 版本化 | 无 | 🟡 中 |
| §50 配置化 | JSON 配置已是强项 | 🟢 达成 |

---

## K. 推荐迁移方案

### K1. 目标架构（对齐规格 §2）

```
Provider Layer   (FPL/StatsBomb/FBref/FotMob/SofaScore/FM/Sofifa)
      │ 统一 FootballDataProvider 接口 + 统一 RateLimiter + ProviderRegistry
Raw Data Layer   (raw_snapshots: source/season/dataset/content_hash/raw_payload)
      │ 身份解析(player_identity_map) + 校验
Canonical Layer  (players / player_seasons / canonical_metrics + metric_provenance)
      │ Metric Resolver(源优先级 + conflict 检测)
Feature Engine   (per90 → 联赛/位置调整百分位 → derived_metrics)
Position Model   (12位置 × 8维权重，真落地)
Rating Engine    (Performance / Ability(FM+Sofifa) / Potential / Market Value)
      │
API → Frontend   (球员列表 / 详情页 / 雷达 / Provider 健康面板)
```

### K2. 目标数据库 ERD（新增/改动）

**新增表**：
- `seasons`、`competition_seasons`（多联赛多赛季）
- `provider_registry`（= source_status 升级：priority/coverage/enabled/last_success_at/last_failure_at/failure_count）
- `raw_snapshots`（source/competition/season/dataset/retrieved_at/content_hash/row_count/status/parser_version/raw_payload）
- `player_seasons`（player × season 的上下文：club/minute/appearances/position，从 player_stats 拆出）
- `canonical_metrics`（长表：player_id/season_id/metric_name/value/source_provider/source_type/calculation_version/confidence）
- `fm_attributes`、`sofifa_attributes`（含 CA/PA，1-20 → 0-100 归一）
- `metric_conflicts`、`data_quality`（coverage/confidence/conflicts/stale/small_sample）

**扩展表**：
- `player_external_ids` → `player_identity_map`（+confidence/match_method/verified）
- `stat_provenance` → `metric_provenance`（对齐 canonical metric，加 retrieved_at）
- `player_ratings` → 拆 `performance/ability/potential` 三个组件 + 版本号

**保留/兼容**：`player_stats` 暂作 legacy，迁移期继续写，评分切到 canonical 后退役。

### K3. Provider Interface 设计（Python ABC）

```python
class FootballDataProvider(ABC):
    name: str                          # "fbref" / "statsbomb" / ...
    supported_metrics: list[str]
    supported_competitions: list[str]

    @abstractmethod
    def get_available_competitions(self) -> list[dict]
    @abstractmethod
    def get_available_seasons(self, competition: dict) -> list[dict]
    @abstractmethod
    def fetch(self, competition, season, dataset) -> RawSnapshot   # 经统一 RateLimiter
    @abstractmethod
    def parse(self, raw: RawSnapshot) -> list[CanonicalMetric]      # 纯函数，不触 DB
```

- `RateLimiter`：统一 request queue + concurrency + cooldown + backoff，按 provider 配置。
- `ProviderRegistry`：注册/启停/状态，Rating Engine 和 Frontend **不 import 任何具体 Adapter**。
- 现有 6 个 ETL 脚本 → 重构为 6 个 Adapter 的 `fetch`/`parse` 方法，**保留原 `--season` CLI 作为手动触发入口**（兼容现有 README 命令）。

### K4. Canonical Metric Schema（长表，规格 §17/§18）

```sql
canonical_metrics(
  id, player_id FK, season_id FK,
  metric_name,              -- "progressive_passes_per90"（无 provider 前缀）
  value NUMERIC,
  source_provider,          -- fbref/statsbomb/... (仅用于 lineage)
  source_type,              -- DIRECT/STATSBOMB_DERIVED/SELF_DERIVED/PROXY/ESTIMATED/MISSING
  calculation_version,
  confidence,
  retrieved_at
)
```
+ `metric_provenance` 记录「谁、何时、何法、可信度」，评分引擎**只读 canonical_metrics**，不碰 provider。

### K5. Migration Plan（增量，分阶段验收）

| Phase | 内容 | 验收 | 现有功能影响 |
|---|---|---|---|
| **1 审计** | 本文档 | 你确认 | 无 |
| **2 Schema** | 加 seasons/competition_seasons/provider_registry/raw_snapshots/player_seasons/canonical_metrics/metric_provenance；扩展 identity_map | migration 通过；旧表可用 | 无（纯加表） |
| **3 Provider 框架** | FootballDataProvider ABC + RateLimiter + Registry；source_manager 收敛进 registry | 单测 | 无 |
| **4–7 Adapters** | FBref/StatsBomb/FotMob/SofaScore 迁移为 Adapter（写 raw_snapshots + canonical_metrics） | 数据导入结果一致 | seed_fpl/import_* CLI 仍可用 |
| **8 Canonical Mapper** | 身份解析 + 校验 + metric 解析 + source conflict | 单测 + conflict 报告 | 无 |
| **9 评分切源** | scoring 改读 canonical_metrics（读 config 位置权重真落地 12 位置） | 评分与迁移前可解释性提升，coverage/confidence 仍出 | 评分结果允许有差异，需对照 |
| **10 FM/Sofifa** | fm/sofifa Adapter + ability/potential rating | 端到端 | 无 |
| **11 身价独立** | market value 模型脱离 rating，加 contract/国际级别输入 | 估值仍正常 | 估值输出一致 |
| **12 API** | 补齐 11 个端点 | API 测试 | 兼容旧端点 |
| **13 前端** | 列表 + 详情页 + 雷达 + Provider 健康面板 | 可视化可用 | 无 |
| **14 调度/健康** | schedule.yaml + Provider 健康面板数据 | 定时跑通 | 无 |
| **15 测试** | Provider 独立性/缺失/冲突/恢复 5 组测试 | 全绿 | 无 |

---

## 待你确认的 3 个决策点

1. **`player_stats` → `canonical_metrics` 长表重构**是本次最大改动。是否接受「先加新表并行、评分切源、再退役旧表」的三段式（推荐），还是希望保留 `player_stats` 只做增量补丁？
2. **前端技术栈**：规格要雷达图 + 详情页 + 健康面板。你倾向哪个？（如：纯静态 + 现成图表库 / Next.js / Vue / 单页 HTML+ECharts）——这决定 Phase 13 的工作量。
3. **FM/Sofifa 数据来源**：FM 属性通常来自导出脚本或社区 DB，Sofifa 无官方 API（需手动/第三方）。是否已有 FM/Sofifa 数据文件，还是先做 Schema + Adapter 骨架、数据后补？

确认后我按 Phase 2 → 开始逐阶段实现，每阶段跑测试 + 出变更摘要。
