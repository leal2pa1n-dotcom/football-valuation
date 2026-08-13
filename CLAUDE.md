# CLAUDE.md — Football Player Intelligence Platform

> **当前阶段（2026-08-13）**：Phase 15 / 15 已完成。架构审计已做过（见
> `ARCHITECTURE_AUDIT.md`），进度见 `docs/progress/PROGRESS.md`。**不要重新做完整审计**
> —— 直接读取现有代码验证当前状态，增量修改，不要推倒重来。

> **数据源可用性（务必先看，不要假设）**：先检查真实 API 响应、已有数据库字段和实际
> 数据覆盖率，再实现 Adapter；任何不存在或无法验证的 endpoint、字段、公式都**不要自行编造**。
> 当前实测：FPL 可用（主源）；StatsBomb 仅 PL 2015/16 免费事件；FBref=Cloudflare 403；
> SofaScore=403 WAF；FotMob=404 下线；FM/Sofifa=离线静态导入（无官方 API）。

---

你正在开发一个足球球员数据与能力分析平台（Football Player Intelligence Platform）。

你的任务不是简单增加几个页面，而是在现有项目基础上，建立一套可扩展、多数据源、可追溯、位置相关的球员能力评价系统。

==================================================
0. 执行原则
==================================================

开始修改代码之前：

1. 先扫描整个现有项目。
2. 阅读：package.json / pyproject.toml、数据库 schema、API routes、数据采集代码、
   scoring/rating 代码、前端页面、config 文件。
3. 输出：当前项目架构、当前数据源、当前数据库结构、已有功能、当前指标覆盖率、当前存在的问题。
4. 不要直接重写现有系统。5. 优先增量修改。6. 如果发现设计冲突，先选择向后兼容的方案。
7. 不要为了“完整”而制造虚假数据。

核心原则：`RAW DATA ≠ DERIVED DATA ≠ PROXY DATA ≠ MODEL SCORE`

绝对禁止：
- 将缺失值填充为 0
- 将不同来源直接平均
- 将 Proxy 当成真实统计
- 将 FM / Sofifa Overall 当成现实足球表现评分
- 将一个数据源硬编码进 Rating Engine
- 因单个数据源不可用导致整个 pipeline 失败

==================================================
1. 产品目标
==================================================

建立一个类似现代足球数据平台 + Football Manager / EA FC 能力展示的系统。

系统最终需要支持：球员搜索、球员列表、球员筛选、点击球员进入详情页、现实比赛表现分析、
FM 属性展示、Sofifa 属性展示、统一 0-100 能力模型、Position-Specific Rating、Potential Rating、
Market Value Estimate、多维雷达图、Percentile 数据图、历史赛季趋势、数据源比较、数据覆盖率、
数据可信度、数据冲突检测。

==================================================
2. 数据源架构
==================================================

设计统一 Source Adapter。必须实现：FBrefAdapter、StatsBombAdapter、FotMobAdapter、
SofaScoreAdapter、FootballManagerAdapter、SofifaAdapter。

注意：SofaScore / FotMob 等非官方接口不得作为强依赖。

如果某个 Source 不可用：`AVAILABLE → RETRY（有限次数）→ MARK UNAVAILABLE → FALLBACK → CONTINUE PIPELINE`

禁止：绕过 Cloudflare、破解 CAPTCHA/Turnstile、修改 TLS 指纹、代理池/IP 轮换、高并发轰击、
绕过 robots 或访问控制。

如果 FBref / SofaScore / FotMob 返回 403/429/Challenge：必须识别状态、记录日志、
停止该 source 请求、使用 fallback、不影响其他 source。

==================================================
3. Source Priority
==================================================

默认优先级（只决定 canonical primary value，不删除其他来源，所有来源值都保留）：

- SCORING: FBref > StatsBomb > FotMob
- CREATING: StatsBomb > FBref > FotMob
- PROGRESSION: StatsBomb > FBref > FotMob > Derived
- BALL_CONTROL: FBref > SofaScore > FotMob > StatsBomb > Derived
- DRIBBLING: SofaScore > StatsBomb > FotMob > FBref
- DEFENDING: SofaScore > StatsBomb > FBref > FotMob
- PRESSING_PROXY: StatsBomb > Proxy > Missing
- AERIAL: SofaScore > StatsBomb > FotMob > FBref

==================================================
4. Canonical Player Schema
==================================================

统一球员模型字段：player_id, canonical_name, display_name, date_of_birth, age, nationality,
second_nationality, height, preferred_foot, primary_position, secondary_positions, position_group,
role, club_id, club_name, league_id, league_name, season_id, market_value, market_value_currency,
created_at, updated_at。

==================================================
5. Source Identity Mapping
==================================================

建立 `player_identity_map`：player_id, provider, provider_player_id, provider_player_name,
confidence, match_method, verified, created_at, updated_at。支持 fbref_id/statsbomb_id/fotmob_id/
sofascore_id/fm_id/sofifa_id。**绝对不能使用 canonical_name 直接充当主键。**

==================================================
6. 原始数据层
==================================================

建立 Raw Data Layer（raw_fbref/raw_statsbomb/raw_fotmob/raw_sofascore/raw_fm/raw_sofifa）。
每条原始数据保存：source, source_id, request_url/source_reference, retrieved_at, raw_payload,
content_hash, parser_version。

==================================================
7. Metric Provenance
==================================================

建立 `metric_provenance`：player_id, season_id, metric_name, value, source, source_field,
source_type(DIRECT/DERIVED/PROXY/ESTIMATED/MISSING), calculation_method, calculation_version,
confidence, retrieved_at, updated_at。所有指标必须能追溯「这个数字从哪里来的」。

==================================================
8. 100 个 Canonical Metrics
==================================================

8 个 Dimension：SCORING / CREATING / PROGRESSION / BALL_CONTROL / DRIBBLING / DEFENDING /
PRESSING_PROXY / AERIAL。每维度下的指标见 `config/stat_definitions.json`（100 字段规格）。
完整列表（节选）：

- SCORING: goals, non_penalty_goals, goals_per90, np_goals_per90, xg, np_xg, xg_per90,
  shots, shots_per90, shots_on_target_per90, finishing_delta, touches_in_box_per90
- CREATING: assists, assists_per90, xg_assist, xa_per90, key_passes, key_passes_per90,
  shot_creating_actions, sca_per90, passes_into_penalty_area, passes_into_box_per90,
  through_balls, crosses_completed, crosses_into_box
- PROGRESSION: progressive_passes, progressive_passes_per90, progressive_carries,
  progressive_carries_per90, progressive_pass_distance, progressive_carry_distance,
  progressive_distance_per90, passes_into_final_third, passes_into_final_third_per90,
  carries_into_final_third, carries_into_final_third_per90, carries_into_box, carries_into_box_per90
- BALL_CONTROL: passes_attempted, passes_completed, pass_completion_pct, passes_under_pressure,
  pass_completion_under_pressure_pct, miscontrols, miscontrols_per90, dispossessed,
  dispossessed_per90, turnovers, turnovers_per90, successful_carries, ball_retention_rate
- DRIBBLING: dribble_attempts, successful_dribbles, dribble_success_pct, dribbles_per90,
  successful_dribbles_per90, dribble_failed_per90, progressive_carries_per90, carry_distance_per90,
  carries_into_final_third_per90, carries_into_box_per90, carry_success_rate, dribble_progression_value
- DEFENDING: tackles, tackles_won, tackle_success_pct, interceptions, interceptions_per90, blocks,
  clearances, recoveries, recoveries_per90, defensive_duels, defensive_duels_won,
  defensive_duel_win_pct, errors_leading_to_shot, errors_leading_to_goal
- PRESSING_PROXY: pressures, pressures_per90, pressure_success, pressure_success_pct,
  counterpress_actions, counterpress_recoveries, final_third_defensive_actions,
  final_third_recoveries, possession_won_final_third, defensive_actions_after_loss, pressing_proxy_score
- AERIAL: aerial_duels, aerial_duels_won, aerial_duels_lost, aerial_win_pct, aerial_duels_per90,
  aerial_wins_per90, offensive_aerial_duels, offensive_aerial_wins, defensive_aerial_duels,
  defensive_aerial_wins, offensive_aerial_win_pct, defensive_aerial_win_pct

==================================================
9. Metric Type
==================================================

每个 metric 定义 metric_type：DIRECT / DERIVED / PROXY / MISSING。
示例：successful_dribbles = SofaScore DIRECT / StatsBomb DERIVED / FBref MISSING；
pressing_proxy_score = PROXY。

==================================================
10. Normalization
==================================================

所有现实比赛数据：`RAW → Per90 → Context Adjustment → Percentile → 0-100`。
支持 Per90、Per possession、Percentile、League adjusted percentile、Position adjusted percentile。
不要直接拿绝对统计值比较不同位置球员。

==================================================
11. Position Model
==================================================

支持 ST/CF/LW/RW/CAM/CM/DM/LB/RB/LWB/RWB/LCB/CB/RCB/GK 及 Role（Poacher/Target Man/
Box-to-Box/Anchor/Ball Playing Defender 等，见 `config/positions.json`）。

==================================================
12. Position-Specific Weights
==================================================

用配置文件（`config/position_weights.json`），不硬编码。默认 ST 35/12/8/8/10/3/10/14，CF 25/22/12/12/10/3/8/8，
LW/RW 18/18/20/7/22/3/7/5，CAM 15/30/18/12/12/3/7/3，CM 8/15/22/20/8/15/9/3，DM 3/10/20/22/4/28/10/3，
LB/RB 3/12/20/12/10/28/10/5，LWB/RWB 5/18/23/8/15/18/10/3，CB 2/5/15/12/3/40/5/18。

==================================================
13. Missing Data Handling
==================================================

绝对禁止 missing=0；必须 missing=NULL。评分时 available_weight = sum(weights of available
dimensions)，normalized_weight = original_weight / available_weight，重新归一化。
最终同时输出 rating / data_coverage / confidence。

==================================================
14. Coverage
==================================================

定义 metric_coverage / dimension_coverage / player_coverage。例如 AERIAL 82%、DRIBBLING 91%、
PRESSING_PROXY 31%，整体 data_coverage。

==================================================
15. Confidence
==================================================

A=Direct official/licensed、B=High-confidence derived、C=Proxy、D=Estimate、F=Missing；
最终 confidence = 0~1。

==================================================
16. Source Conflict
==================================================

禁止平均多源（如 (2.3+1.8+2.1)/3）。应当：选择 primary source、保存 alternatives、计算 spread、
标记 metric_conflict。conflict_threshold 可配置。

==================================================
17. Football Manager Database
==================================================

加入 FM 数据但与现实数据分离。建立 fm_technical_attributes / fm_mental_attributes /
fm_physical_attributes / fm_goalkeeping_attributes / fm_position_attributes。保留原始 1-20 数值，
并建立 normalized 0-100：`fm_attribute_normalized = (raw_value - 1) / 19 * 100`。
保留 FM CA/PA 原始值。

**来源文件/版本必须明确**（本地 FM 导出文件路径 + edition 标注，如 FM2024）。

==================================================
18. Sofifa
==================================================

保留原始 EA/Sofifa 数据：overall/potential/pace/shooting/passing/dribbling/defending/physical，
并保存 sofifa_raw_attributes。不要把 Sofifa Overall 直接作为 Performance Rating。
**来源文件/版本必须明确**（本地导出 CSV + edition 标注，如 EAFC25）。

==================================================
19. 三套核心 Rating
==================================================

A. Performance Rating —— 仅用现实比赛统计。
B. Ability Rating —— 综合 Performance、FM、Sofifa（先分别归一化）。
C. Potential Rating —— 综合 Age、FM Potential、Sofifa Potential、Performance trajectory。

==================================================
20. Market Value
==================================================

market_value_estimate 输入：performance_rating, ability_rating, potential_rating, age, position,
league_strength, club_level, minutes, contract_years, international_level。
市场价值模型必须与 Performance Rating 分开，不要 `rating × constant`。

==================================================
21. Player Detail Page
==================================================

`/player/:playerId`：HEADER(Name/Club/League/Position/Age/Nationality/Market Value)、
CORE SCORE(Performance/Ability/Potential)、RADAR(Performance/FM/Sofifa)、PERFORMANCE(8 dim)、
ATTRIBUTES(FM/Sofifa/Unified)、STATISTICS(Raw/Per90/Percentile)、SOURCE COMPARISON、
HISTORY(Season-by-season)、DATA QUALITY(Coverage/Confidence/Source Count/Conflicts)。

==================================================
22. Radar Chart
==================================================

不要用 FBref/FotMob 原始字段画主雷达。三个独立雷达：Performance(8 dim)、FM(FM attributes)、
Sofifa(EA attributes)。Position-specific 雷达（ST/CB 等）配置可扩展。

==================================================
23. 可视化
==================================================

Radar Chart / Attribute Grid / Percentile Bars / Trend Line / Source Comparison /
Position Comparison / League Comparison。现代足球数据平台 + 游戏化信息表达，不复制商业产品界面。

==================================================
24. Player List
==================================================

搜索：name/club/league。过滤：position/age/league/club/nationality。
排序：performance_rating/ability_rating/potential_rating/market_value/age/goals/assists/xg/xa。

==================================================
25. Backend API
==================================================

至少：GET /players、/players/:id、/players/:id/ratings、/players/:id/metrics、
/players/:id/sources、/players/:id/history、/players/:id/attributes/fm、
/players/:id/attributes/sofifa、/players/:id/radar、/players/:id/market-value。

==================================================
26. Database
==================================================

至少：players、player_identity_map、clubs、competitions、seasons、raw_stats、derived_stats、
metric_provenance、player_dimension_scores、player_ratings、fm_attributes、sofifa_attributes、
player_market_values、player_season_history、source_status、data_quality、metric_conflicts。

==================================================
27. Data Pipeline
==================================================

Source Adapter → Raw Data → Identity Resolution → Canonical Mapping → Normalization →
Derived Metrics → Feature Engineering → Position Model → Dimension Scores → Performance Rating →
FM/Sofifa Integration → Ability Rating → Potential Rating → Market Value → Database → API → Frontend。

==================================================
28. Scheduler
==================================================

daily: data health check；weekly: source sync；weekly: rating recalculation；
weekly: market value recalculation。配置化：schedule.yaml。

==================================================
29. Source Health System
==================================================

每 Source 状态：AVAILABLE/DEGRADED/RATE_LIMITED/FORBIDDEN/CLOUDFLARE_CHALLENGE/TIMEOUT/
SERVER_ERROR/DISABLED。系统自动 detect/log/stop/fallback，但绝不绕过访问限制。

==================================================
30. Caching
==================================================

raw snapshots + content hashes + parser versions。内容 hash 不变则 skip reprocessing，
变了则重新处理。

==================================================
31. Versioning
==================================================

所有评分配置版本化：calculation_version、position_model_version、metric_definition_version（如 v1.0/v1.1/v2.0）。

==================================================
32. 测试
==================================================

Unit/Integration/Data Validation/Rating/API 测试。至少覆盖：missing values、conflicting sources、
duplicate players、position changes、source unavailable、malformed API response、403、429、
zero minutes、insufficient sample size。

==================================================
33. Sample Size
==================================================

禁止用极少分钟数算可靠评分。配置 minimum_minutes（如 <450 分钟可算 raw metrics 但 confidence 降低，
并 small_sample=true）。

==================================================
34. 输出要求
==================================================

实现前先输出：A.当前项目分析 B.需修改文件 C.新增文件 D.数据库 migration E.API 变化 F.前端变化
G.Source Adapter 设计 H.Metric Mapping I.Rating Formula J.风险和依赖。实现时每完成一个模块跑测试，
不一次性改全部文件，不破坏现有功能，所有关键计算有单元测试。

==================================================
35. 最终验收标准
==================================================

系统必须能够：接入现有数据源、支持 FM、支持 Sofifa、建立统一 Player Schema、建立 Identity Mapping、
保存原始数据/数据来源/数据血缘、计算 100 指标、生成 8 Dimension Scores、按位置加权、
生成 Performance/Ability/Potential Rating、生成 Market Value Estimate、处理 Missing、处理 Source Conflict、
计算 Coverage/Confidence、自动处理 Source Failure、提供 Player API/Detail Page、Performance/FM/Sofifa 雷达、
历史趋势、Source Comparison、搜索/筛选/排序、所有关键模块有测试。

目标不是「做一个漂亮的球员页面」，而是建立可追溯、可扩展、可验证、可替换数据源、位置相关、
多模型融合的足球球员能力数据库。
