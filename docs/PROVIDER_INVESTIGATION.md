# Provider 调查与接入状态

> 原则（spec §4/§30）：**任何 Provider 接入前先调查，再决定是否实现 Adapter**。调查清单见下方模板。
> 现状：已接入 7 个、待调查 4 类（FootyStats/SportsDT/Marzdata/Transfermarkt + 中国国内站）。

## 已接入（✅）

| Provider | Tier | 覆盖 | 状态 |
|---|---|---|---|
| FPL | I 专项 | 英超（官方 API） | ✅ 主源之一 |
| StatsBomb | — | PL 2015/16 事件级（Open Data） | ✅ 推进/盘带/压迫/空中 |
| FBref | E | 历史/高级统计（Cloudflare，手动 CSV） | ✅ 可拔插 |
| FotMob | — | 25/26 出场+评分（data.fotmob.com） | ✅ 已打通 |
| FM | F | 能力/潜力（爆棚静态导入） | ✅ |
| SoFIFA | G | Overall/Potential/六维（静态 CSV） | ✅ |
| SofaScore | D | 403 WAF | ⚠️ 已注册但禁用（不绕过） |
| Sportmonks | — | 免费版仅丹麦超+苏超 | ⚠️ 客户端已建，免费版覆盖极窄 |

## 待调查（🔍，先按清单评估，再实现 Adapter）

### 1. FootyStats（Tier A · 全球广覆盖）
- **价值**：全球大量联赛的**基础覆盖**（联赛/球队/球员/比赛/基础统计/高级统计/历史）。
- **调查清单**：
  1. 提供：league/team/player/match 数据 + basic/advanced stats + history
  2. 覆盖联赛：~1500 联赛（重点：欧洲低级别 + 亚洲 + 南美）
  3. 赛季：多年历史（视付费档）
  4. 获取：REST API（JSON），需 API key
  5. 中国大陆可访问性：**待验证**（国际站，可能需要代理）
  6. 更新频率：比赛日实时 + 每日
  7. 球员 ID 稳定性：**待验证**
  8. 历史数据：**支持**（付费档）
  9. 可用字段：goals/assists/xG/rating/appearances 等
  10. 缺失字段：FM/SoFIFA 能力值、详细逐事件
  11. 登录：需 API key（免费档额度低）
  12. 风险：免费档额度、中国访问；fallback = SportsDT/Marzdata/缓存

### 2. SportsDT（Tier B · 中国/亚洲）
- **价值**：中国联赛 + 亚洲 + 部分欧洲/南美，中国访问稳定。
- **调查清单**：API 覆盖/中国联赛/亚洲/历史/实时/球员/球队/比赛 → **全部待验证**（需注册 + 看文档）。

### 3. Marzdata / 火星数据（Tier C · 国内 fallback）
- **价值**：国际 Provider 在中国大陆不稳定时的 fallback。
- **调查清单**：API/联赛/实时/WebSocket/历史 → **待验证**。

### 4. Transfermarkt（Tier H · 身价/转会）
- **价值**：Market Value + Transfer History + Contract + Bio。
- **现实**：无官方 API（AWS CAPTCHA），只能静态 CSV/Excel 导入（已有 `etl/importers.py`）。
- 风险：手动导出，无自动更新。

### 5. 中国国内网站（懂球帝/直播吧/虎扑/搜达/球探/新浪/腾讯/网易/足协/中足联/俱乐部官网）
- 原则：官方 API 优先 → 公开接口 → 最后才网页解析；每站独立 Adapter；遵守 robots/条款。
- **现状：全部待调查**，尚未确定哪个有可用公开接口。

## 中国内网策略（spec §6）

```
International Layer   SofaScore / FBref / FootyStats
                           ↓ 不可访问
China Layer          SportsDT / Marzdata / 国内站
                           ↓ 都不可用
Fallback             cached raw_stats（标记 stale）
```

`Provider Resolver` 输入 (competition, season, metric, region) → 输出 (best_provider, fallback_provider)，考虑 coverage/quality/availability/freshness/confidence。

## 下一步（需你提供信息）

要真正接入 FootyStats / SportsDT / Marzdata，我需要你提供：
1. **API key / 账号**（哪个 Provider 的、什么付费档）；
2. 或**官方文档链接**（我来读文档写 Adapter）。

没有 key/文档，我只能写 Adapter 骨架（像 Sportmonks 那样），无法验证字段。
