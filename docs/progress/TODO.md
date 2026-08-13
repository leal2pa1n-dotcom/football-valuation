# 待办清单（规格对照，2026-08-13）

> **状态更新**：A1–A6 已拍板并全部落地；B1–B3、D 已完成（62 测试全绿）。仅剩 C（被数据源卡住，长期）。
> 完整差距见 `SPEC_GAP_ANALYSIS.md`。
> 标记：🔴 需你决策 · 🟡 可做不卡源 · ⚪ 被数据源卡住 · ✅ 已完成

## A. 冲突待决策（🔴 → 已拍板 ✅）

- [x] **A1. Source Priority → Provider Registry 架构** —— `registry.source_priority_order()` 动态解析（ACTIVE/DEGRADED 按 priority 排序，禁用源靠后），替换硬编码 DEFAULT_CHAIN。fotmob/sofascore 标记 disabled。
- [x] **A2. Ability 融合权重** —— performance/game = 0.5/0.5（保持不变）
- [x] **A3. FM 0.6 / Sofifa 0.4** —— game_blend 进 `rating_model.json`，年龄曲线独立计算
- [x] **A4. JSONB** —— 不拆 5 张 FM 表
- [x] **A5. 统一重命名** —— `player_external_ids`→`player_identity_map`、`canonical_metrics`→`metric_provenance`、`raw_snapshots`→`raw_stats`（models + schema + migration + 全引用）
- [x] **A6. 最低覆盖率门槛 60%** —— `min_coverage=0.6`，`/ratings` 返回 `is_formal`，前端「仅正式评分」开关 + 「非正式」徽章

## B. 不卡数据源、可直接做（🟡 → 已完成 ✅）

- [x] **B1. Market Value 补齐输入** —— 新增 `minutes` + `club_level` 乘数（§20 全部 10 项输入）
- [x] **B2. 前端补充** —— 赛季趋势图、数据质量面板（覆盖率/置信度）、数据来源对比
- [x] **B3. 数据层** —— `derived_stats` 物化表（2536 行 percentile）、`calculation_version` 版本化、FM 归一化落表 `attributes_normalized`

## C. 被数据源卡住（⚪ 长期）

- [ ] C1. 补 ~72 个 canonical metric（FBref/SofaScore/FotMob 解锁）
- [ ] C2. League-adjusted percentile（无多联赛数据）
- [ ] C3. SofaScore/FotMob 直接指标（403/404）

## D. 测试补充（🟡 → 已完成 ✅）

- [x] D1. API 测试（TestClient，12 端点）
- [x] D2. 数据校验测试（zero minutes / small sample / malformed / pct>100）
- [x] D3. 现有 62 测试全绿（Provider 独立性/缺失/冲突/恢复/身份+身价+能力 + API + 校验）

## E. 已完成（本轮，✅）

- [x] 三套 Rating 对齐（Ability/Potential/Market Value 融合）
- [x] 三个独立雷达（Performance/FM/Sofifa）
- [x] Player List 高级筛选（搜索俱乐部、国籍/年龄过滤、goals/assists/xg/xa 排序）
- [x] `/players/:id/history` 赛季趋势端点
- [x] FM 属性 0-100 归一化（§17）
- [x] `CLAUDE.md` + `SPEC_GAP_ANALYSIS.md` + 本 TODO
- [x] 35 个单元测试（Provider 独立性/缺失/冲突/恢复/身份+身价+能力）

## 建议执行顺序

1. **A1–A6 先拍板**（决定 Source Priority 和评分口径，避免返工）
2. **B1 + B2**（不卡源、价值高：补身价输入 + 前端趋势/质量/对比）
3. **D1–D4**（测试补齐，降低后续改动风险）
4. **B3**（数据层优化，非功能）
5. **C1–C3**（等数据源，长期）
