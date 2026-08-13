# 规格 vs 现有实现 — 差距与冲突审计

> 对照 `CLAUDE.md`（完整规格）与当前 Phase 15 实现。日期 2026-08-13。
> 结论：规格约 **70% 已落地**；核心架构（Provider/Canonical/Rating/API/Frontend/测试）已齐。
> 剩余缺口分三类：**冲突（需决策）**、**可补足（不依赖新数据源）**、**被数据源卡住**。

## 一、冲突（规格假设 ≠ 现实/现有设计，需你拍板）

| # | 规格要求 | 现实 / 现有实现 | 性质 |
|---|---|---|---|
| 1 | §3 Source Priority 把 FBref/StatsBomb/FotMob/SofaScore 当各维度 primary | FPL 是唯一可靠的当赛季源（FBref=Cloudflare 403、StatsBomb 仅 2015/16、FotMob=404、SofaScore=403）。现有 `DEFAULT_CHAIN=["fpl","fbref","statsbomb",…]` | **规格需补 FPL 为首选**，其余作为（多数不可用）fallback |
| 2 | §19.B Ability = Performance + FM + Sofifa 综合 | 现有 `ability.py` = FM + Sofifa（Performance 独立） | 设计差异，可配置化 |
| 3 | §19.C Potential = Age + FM PA + Sofifa PA + Performance trajectory | 现有 = FM PA + Sofifa PA（无 Age/trajectory） | 缺口 |
| 4 | §20 Market Value 输入 10 项（3 评分 + club_level + minutes…） | 现有 6 项：rating/age/league/position/contract_years/nationality | 缺口 |
| 5 | §17 FM 拆 5 张表（technical/mental/physical/goalkeeping/position） | 现有 1 张 `fm_attributes` + 4 个 JSONB bucket | 设计差异 |
| 6 | §26 表名 | `player_identity_map`→`player_external_ids`、`metric_provenance`→`canonical_metrics`、`raw_stats`→`raw_snapshots` | 命名差异，功能等价 |

## 二、可补足（不依赖新数据源，高价值）

- [x] `/players/:id/history`（§25）— 赛季趋势，**本次已补**
- [x] FM 属性 0-100 归一化（§17 `(raw-1)/19*100`）— **本次已补**（API `normalized` 字段）
- [ ] 三个独立雷达（§22）— 现有仅 Performance 雷达，缺 FM / Sofifa 雷达
- [ ] Player List 高级筛选/排序（§24）— 现有仅 name 搜索 + position 过滤；缺 club/league 搜索、age/nationality 过滤、goals/xg 排序
- [ ] Market Value 接收 ability/potential（§20）
- [ ] Ability 融合 Performance（§19.B，可配置权重）
- [ ] Potential 加 Age + trajectory（§19.C）
- [ ] `derived_stats` 物化表（§26）— 现有 per90/percentile 即时算，未落表
- [ ] 前端补 Percentile 条形图 / Source Comparison / 赛季趋势（§23）

## 三、被数据源卡住（无法自行编造）

- 100 指标中大量 MISSING：现仅 FPL 13 + StatsBomb 12 + FBref 5 ≈ 28 个 canonical metric，其余 72 个无当赛季来源
- League-adjusted percentile（§10）— 无多联赛数据
- SofaScore / FotMob 的直接指标 — 403 / 404

## 四、已达成（对照验收 §35）

✅ 接入数据源、FM、Sofifa、统一 Player Schema、Identity Mapping、原始数据层（raw_snapshots）、
数据来源/血缘（canonical_metrics + source_type）、8 Dimension Scores、按位置加权、Performance Rating、
Ability/Potential Rating（FM/Sofifa 融合）、Market Value、Missing 处理（不填 0/50）、Source Conflict、
Coverage/Confidence、Source Failure 自动降级（RateLimiter + health）、Player API + Detail Page、
Performance 雷达、历史趋势（身价 + 评分）、搜索/筛选/排序（基础）、测试（32 单测）。
