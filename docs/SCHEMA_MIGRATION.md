# Schema 迁移方案（spec §23 对照）

> 原则（§29）：不破坏现有数据，保留已有功能，逐步迁移。当前 25 张表已覆盖核心链路，新增表按需渐进。

## 已有表 → spec 表名映射

| spec §23 表 | 现有表 | 说明 |
|---|---|---|
| competitions | `competitions` | 已扩展（code/country_code/pyramid_level/coverage_priority…） |
| seasons | `seasons` | ✅ |
| teams | `clubs` | 命名差异（teams vs clubs） |
| players | `players` | ✅ |
| player_team_history | `player_club_history` | ✅ |
| providers | `provider_registry` | ✅ |
| provider_competitions | `competition_external_ids` | ✅（League Registry 新增） |
| provider_teams | `club_external_ids` | ✅ |
| provider_players | `player_identity_map` | ✅（A5 已重命名） |
| identity_map | `player_identity_map` | ✅ |
| raw_stats | `raw_stats` | ✅（A5 已重命名） |
| metric_provenance | `metric_provenance` | ✅（A5 已重命名） |
| player_ratings / player_scores | `player_dimension_scores` | ✅（+ ability/potential/base_potential） |
| normalized_player_stats | `metric_provenance`（长表）+ `derived_stats`（percentile） | ✅ |

## 需新增（渐进，非阻塞）

| 新表 | 用途 | 优先级 |
|---|---|---|
| `countries` | 国家主表（ISO code + 足协 + 大洲），现用 `country_code` 字符串 | 🟡 中（有 country_code 已够用，表化更规范） |
| `competition_provider_coverage` | 每个 competition × provider × season 的覆盖矩阵（available/coverage_level/metrics/quality） | 🟢 高（Provider Resolver 的输入，spec §10） |
| `competition_profiles` | 每个 competition 的 required_metrics / coverage 档（现为 competition.coverage_priority + config） | 🟢 高（Coverage Gate 需要，spec §19） |
| `sync_jobs` / `sync_runs` / `provider_errors` | 同步任务/运行/错误追踪（现 scheduler 用日志） | 🟡 中 |
| `competition_strength` | 全球联赛强度（独立于 pyramid_level，spec §9） | ⚪ 低（未来） |
| `raw_players` / `raw_matches` | 细分 raw 层（现 `raw_stats` 通用） | ⚪ 低（raw_stats 已覆盖） |

## 迁移顺序（建议）

1. `competition_provider_coverage` + `competition_profiles`（Provider Resolver + Coverage Gate 落地，最高价值）
2. `countries`（规范国家，可选）
3. `sync_jobs/sync_runs/provider_errors`（可观测性，可选）
4. `competition_strength`（未来全球联赛强度）

每步：加表 → 迁移 → 兼容层 → 测试 → 切换，不破坏现有评分/前端。
