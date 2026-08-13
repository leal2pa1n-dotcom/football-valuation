# 多联赛数据导入计划（分天可续跑）

> 数据源：API-Football 免费版（~100 请求/天，`page` 上限 3，2022–2024 赛季）。
> 原则：**先 roster（便宜），后球员统计（贵）**。roster 一个联赛 ≈ 20–25 请求，一天约 4–5 个联赛。

## 续跑机制

- `--skip-imported`：跳过 `status='imported'` 的联赛（成功导入后自动标记），重跑不会重复消耗配额。
- 前端「联赛目录」页可随时看每个联赛「已导入 / 未导入」。

## 建议节奏（roster 模式，55 个联赛 ≈ 14 天）

每天跑一条，`--skip-imported` 保证断点续跑：

```bash
cd C:\Users\leal2\Desktop\EXPERI\football_valuation

# 第 1–3 天：A 档（11 个顶级联赛）
python -m etl.import_leagues --priority A --season 2024 --limit 4 --skip-imported

# 第 4–10 天：B 档（29 个，可加 --country 分区域）
python -m etl.import_leagues --priority B --season 2024 --limit 4 --skip-imported

# 第 11–14 天：C 档（15 个低级别联赛）
python -m etl.import_leagues --priority C --season 2024 --limit 4 --skip-imported
```

分区域更细粒度（可选）：

```bash
python -m etl.import_leagues --country ENG --season 2024 --skip-imported   # 英格兰 5 级
python -m etl.import_leagues --country JPN --season 2024 --skip-imported   # 日本
python -m etl.import_leagues --level 1 --season 2024 --skip-imported       # 各国顶级
```

## 球员统计（第二阶段，慢）

`--stats` 每球员 1 请求，一个联赛 ≈ 数百请求，免费版**一天都装不下一个联赛**。选项：

1. **API-Football 付费版**（解除限额）→ 一次性 `--stats` 跑全量；
2. **Sportmonks 付费版** → 其 statistics 端点一次拉一个联赛赛季全员统计（最省）；
3. 免费版**只跑 roster**，统计留给少数 A 档联赛。

## 阶段目标

- **第一阶段**：55 联赛 roster（数万名球员 + 球队 + 联赛体系）→ 前端可搜索/对比/排序。
- **第二阶段**：A 档联赛球员统计（进球/助攻/射门/抢断等）→ 触发评分。
- **第三阶段**：B/C 档按 `coverage_priority` 只补基础统计（出场/进球/助攻），不做 xG/Progressive Pass 等高级指标。

## 验证 ID

7 个联赛标 `verify: true`（Serie C、Primera RFEF、捷克、乌克兰、塞尔维亚、罗马尼亚、克罗地亚）——导入前先 `get_leagues(id)` 核对名字。
