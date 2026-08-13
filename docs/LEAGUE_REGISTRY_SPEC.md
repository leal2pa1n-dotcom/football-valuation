# League Registry + Coverage Specification

> 目标：欧洲 + 东亚 + 南美的**分层多联赛球员数据库**，第一版约 100–150 个 competition、数万名球员。
> 原则：**覆盖范围尽可能广，数据质量按联赛等级动态分层**，不为统一格式牺牲覆盖。

---

## 1. 核心架构

```
                    YOUR FOOTBALL DB
                           │
             ┌─────────────┴─────────────┐
             │                           │
       League Registry              Player Registry
             │                           │
       Competition                   Player
       Season                       Identity / Team History / Position
       Country / Pyramid Level
             │
             ↓
      Provider Coverage (competition × provider 映射)
             │
    ┌────────┼──────────┐
    ↓        ↓          ↓
  FBref   SofaScore    FPL    …   (Provider 可替换，联赛体系不变)
    ↓        ↓          ↓
    └────────┼──────────┘
             ↓
        Raw Statistics → Identity Mapping → Normalization
             ↓
        Metric Provenance → Unified Metrics
             ↓
    ┌────────┴────────┐
    ↓                 ↓
 Ability Engine   Performance Engine
    ↓                 ↓
 Potential         Player Rating
    └────────┬────────┘
             ↓
       Player Ranking (受 Coverage Gate 约束)
```

**关键**：数据库不关心某个 Provider 有没有数据，只关心
`(competition_id, season_id, provider_id, coverage_status)`。

---

## 2. League Registry —— 联赛体系自己维护

联赛名、层级、国家**不由 Provider 决定**，由本库自己定义。

### `competitions` 扩展字段

| 字段 | 说明 | 示例 |
|---|---|---|
| `code` | 稳定内部 ID（唯一） | `ENG_NL_1` |
| `country_code` | ISO 国家码 | `ENG` |
| `federation` | 足协 | `The FA` |
| `pyramid_level` | 金字塔层级（1–5） | `5` |
| `competition_type` | 类型 | `league` / `cup` / `international` |
| `official_name` | 官方名 | `National League` |
| `short_name` | 简称 | `National League` |
| `gender` | 性别 | `men` / `women` |
| `coverage_priority` | 数据完整度档位 | `A` / `B` / `C` |
| `required_metrics` | 该档位达标所需指标数 | 见 §3 |
| `status` | 状态 | `active` / `inactive` |

### `competition_external_ids`（Provider 映射，新表）

```
competition_id (内部) ──< provider_competition
```

| 字段 | 说明 |
|---|---|
| `competition_id` | 内部 ID |
| `provider` | `fbref` / `sofascore` / `fotmob` / `api_football` / `transfermarkt` / `fm` |
| `provider_competition_id` | 该 Provider 的联赛 ID |

示例：

```text
ENG_NL_1 (National League)
├── api_football  = 43
├── sofascore     = (待定)
├── fbref         = 9/National-League
├── transfermarkt = GB5
```

**Provider 可随便替换，`ENG_NL_1` 这个体系不变。**

---

## 3. Coverage Priority —— 三档数据完整度

不用简单 `tier`（不同国家「第三级」不是一回事），也不为低级别联赛强行找 xG/xA。

| 档位 | 名称 | 内容 | 默认 required_metrics |
|---|---|---|---|
| **A** | Full | 比赛 + 球员 + Advanced Stats + FM + SoFIFA + 身价 + 转会历史 | 50 |
| **B** | Standard | 比赛 + 基础统计 + FM + SoFIFA + 身价 | 30 |
| **C** | Basic | 球员 + 球队 + 出场 + 进球 + 助攻 + FM/SoFIFA | 15 |

配置在 `config/coverage_priority.json`，可按联赛覆盖能力调。

---

## 4. Coverage Gate —— 替代全局 60%（A6 升级）

不再「全球统一 60% 覆盖率才进排名」，改为 **竞争档案驱动**：

```text
competition_profile (coverage_priority → required_metrics)
        ↓
coverage_score = available_metrics / required_metrics
        ↓
ranking_eligibility = coverage_score >= tier_threshold
```

| 档位 | ranking_threshold |
|---|---|
| A | 0.80 |
| B | 0.60 |
| C | 0.60 |

示例：
- 英超 A 档：required 50 / available 47 → coverage 94% → 可完整排名。
- 某南美 C 档：required 15 / available 12 → coverage 75% → 仍可排名。

**不要因为低级别联赛缺 xG/Progressive Pass 就把它踢出排名。**

---

## 5. 第一版范围（建议）

| 区域 | 范围 | 档位建议 |
|---|---|---|
| 英格兰 | Tier 1–5 | 1-2=A，3=B，4-5=C |
| 法/意/西/德 | Tier 1–3 | 1=A，2=B，3=C |
| 荷/葡/比 | Tier 1–2 | 1=A，2=B |
| 欧洲其他 | Tier 1 | B（视数据源） |
| 中日韩 | Tier 1–2 | 1=B，2=C |
| 阿根廷/乌拉圭/巴西 | Tier 1–2 | 1=A/B，2=B/C |
| 南美其他 | Tier 1 | C |

约 **100–150 个 competition**。

---

## 6. 与现有实现的对接

- `competitions` 表扩展（§2 字段）+ 新增 `competition_external_ids`。
- `config/leagues.json` 升级为 League Registry 格式（code / country_code / pyramid_level / coverage_priority / providers）。
- A6 的 `min_coverage=0.6` 改为按 `coverage_priority` 的 `ranking_threshold`（保留 `is_formal` 字段语义不变，值改为竞争档案驱动）。
- 评分引擎不变：Performance/Ability/Potential 仍按 8 维度计算；Coverage Gate 只决定**排名资格**，不改变评分本身。
