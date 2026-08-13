# Football Player Valuation Database

一个**可持续更新**的球员估值数据库（不是简单拼接几个网站数据）。

核心设计：多数据源获取 → 数据血缘追踪 → 位置特定评分模型 → 身价模型 → 历史快照。

## 架构

```
数据源层 (FPL / API-Football / FBref / StatsBomb / Transfermarkt)
        ↓  ETL + 数据血缘 (stat_provenance)
原始统计 (player_stats，按赛季)
        ↓  标准化 + 百分位 + 位置权重
100 字段 → 8 维度评分 (player_dimension_scores)
        ↓  覆盖率 + 置信度
综合评分 (0-100)
        ↓  年龄曲线 + 联赛强度
身价模型 (player_market_values)
```

### 核心表（13 张）

| 表 | 用途 |
|---|---|
| `competitions` / `clubs` | 赛事 / 俱乐部 |
| `club_external_ids` / `player_external_ids` | 跨源 ID 映射（API-Football/FPL/Opta/TM...） |
| `players` | 球员主表（内部 ID + 简中常用名 `name_zh`） |
| `player_club_history` | 球员历史俱乐部 |
| `player_stats` | 赛季表现统计（原始 + 衍生指标） |
| `player_market_values` | **估值核心表**（player + date + provider + type） |
| `player_ratings` | 旧版评分（已被 dimension_scores 取代） |
| `player_dimension_scores` | **8 维度评分 + 覆盖率 + 置信度** |
| `stat_provenance` | **数据血缘**：每个指标的来源/版本/质量/置信度 |
| `transfers` | 真实转会费（与估值区分） |
| `player_consensus_values` | 多源综合估值 |

## 评分模型

### 位置特定 8 维度权重

配置在 `config/position_weights.json`，权重可改。维度：SCORING / CREATING / PROGRESSION / BALL_CONTROL / DRIBBLING / DEFENDING / PRESSING_PROXY / AERIAL（门将 5 维度）。

### 100 字段规格

`config/stat_definitions.json` 定义 100 个字段，每个字段标注：
- `source_type`：DIRECT / DERIVED / PROXY / MISSING
- `source`：api / statsbomb / self
- 计算方式 + 评分权重

### 关键规则

1. **缺失不填 0/50**：维度内 + 跨维度双重权重重归一化
2. **覆盖率** `data_coverage`：理想权重中被真实数据覆盖的比例
3. **置信度** `confidence`：覆盖率 × 出场时间因子
4. **降级链**：`DIRECT → STATSBOMB → DERIVED → PROXY → MISSING`
5. **数据血缘**：`stat_provenance` 记录每个指标的来源、计算版本、质量

## 快速开始

### 1. 安装 PostgreSQL

已安装 PostgreSQL 17。默认连接：`localhost:5432`，user `postgres`，password `postgres`。

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置

```bash
cp .env.example .env   # 填入 API_FOOTBALL_KEY
```

### 4. 初始化数据库

```bash
python -m db.init_db
```

### 5. 数据灌入（按需选择）

```bash
# FPL 免费数据（25/26 当前赛季，581 球员）
python -m etl.seed_fpl

# API-Football（免费版仅 2022-2024 赛季）
python -m etl.runner --season 2024

# 跨源去重（合并 fpl + api_football 重复球员）
python -m etl.dedup

# 简中常用名
python -m etl.apply_zh_names

# FBref CSV 导入（射门/传球/防守/控球/杂项，手动导出）
python -m etl.import_fbref --season "2025/26"

# StatsBomb 事件数据（自动抓取，PL 2015/16 等免费赛事）
python -m etl.import_statsbomb --comp 2 --season 27 --season-label "2015/16"

# Transfermarkt/CIES 估值 CSV
python -m etl.importers --file values.csv --provider TM
```

### 6. 计算评分 + 身价

```bash
python -m rating.pipeline --season "2025/26"
```

### 7. 启动 API

```bash
uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
# 文档：http://127.0.0.1:8000/docs
```

### 8. 每日自动更新

```bash
python -m scheduler.jobs
```

## API 端点

| 端点 | 说明 |
|---|---|
| `GET /players` | 球员列表（`search`/`club`/`position` 过滤） |
| `GET /players/{id}` | 球员详情（外部 ID、历史、统计、估值） |
| `GET /ratings` | **评分列表**（8 维度 + 覆盖率 + 置信度 + 身价） |
| `GET /market-values` | 估值列表（`player_id`/`provider`/`as_of`） |
| `GET /market-values/history/{player_id}` | 单球员估值历史 |
| `GET /clubs` | 俱乐部列表 |
| `GET /health` | 健康检查 |

## 数据源

| 数据源 | 类型 | 提供 | 状态 |
|---|---|---|---|
| **FPL** | API | 25/26 基础统计（xG/xA/ICT/防守） | ✅ 免费 |
| **API-Football** | API | 球员/球队/统计 | ⚠️ 免费版仅 2022-2024 |
| **FBref** | CSV | 射门/传球/防守/控球/杂项 | ⚠️ Cloudflare，需手动导出 |
| **StatsBomb Open Data** | 事件 | 推进/盘带/空中/压迫/拦截 | ✅ 免费（PL 2015/16 等） |
| **Transfermarkt** | CSV | 市场身价 | ❌ AWS CAPTCHA，手动导出 |
| **CIES/KPMG** | CSV | 转会估值 | ❌ 无 API，手动导入 |

## 项目结构

```
football_valuation/
├── config/              # 评分模型配置（权重/100字段/联赛强度/年龄曲线）
│   ├── position_weights.json
│   ├── stat_definitions.json
│   ├── league_strength.json
│   ├── age_curve.json
│   └── positions.json
├── db/                  # PostgreSQL schema + SQLAlchemy 模型
├── etl/                 # 数据获取 + 导入
│   ├── seed_fpl.py          # FPL 灌入
│   ├── runner.py            # API-Football ETL
│   ├── dedup.py             # 跨源去重
│   ├── normalize.py         # 姓名标准化匹配
│   ├── apply_zh_names.py    # 简中常用名
│   ├── importers.py         # 估值 CSV 导入
│   ├── import_fbref.py      # FBref CSV 导入
│   └── import_statsbomb.py  # StatsBomb 事件数据
├── rating/              # 评分引擎
│   ├── normalization.py     # per-90 + 百分位
│   ├── scoring.py           # 维度评分 + 位置权重 + 覆盖率/置信度
│   ├── market_value.py      # 身价模型（年龄曲线 + 联赛强度）
│   └── pipeline.py          # 计算流水线
├── api/                 # FastAPI
└── scheduler/           # 定时任务
```

## 设计原则

1. **内部 ID**：`players.id` 是唯一主键，绝不靠姓名做关联。
2. **跨源映射**：`player_external_ids` 保存各数据源的 ID。
3. **估值分区**：`(player, date, provider, type)` 唯一，可同时保存 TM/CIES/KPMG/MODEL 多套估值。
4. **历史快照**：每次更新都带 `valuation_date`，保留时间序列。
5. **估值 ≠ 转会费**：`transfers` 表独立记录真实成交价。
6. **数据血缘**：每个指标通过 `stat_provenance` 追踪来源和计算版本。
7. **缺失不伪装**：评分模型明确报告覆盖率，绝不把缺失数据当 0 或均值。
