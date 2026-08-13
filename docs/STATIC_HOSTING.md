# 国内无 VPN 浏览数据库快照 —— 静态托管指南

> `export.html` 是**自包含快照**（数据已内嵌，无需服务器/数据库），放到任何静态托管就能让国内 IP 直接打开。
> GitHub 国内访问不稳，所以把快照托管到国内平台是最省事的路。

## 前置：先更新快照

每次数据变化后重新生成：

```bash
cd C:\Users\leal2\Desktop\EXPERI\football_valuation
python -m etl.export_static      # 生成 export.html（双击本地也能看）
```

---

## 方案 A：Gitee Pages（免费，最像 GitHub Pages）

1. 注册 https://gitee.com 并**实名认证**（国内平台都要求）。
2. 新建仓库（名字随意，如 `football-valuation`）。
3. 把 `export.html` 传上去（网页上传，或 git push）。
4. 进入仓库 → **服务 → Gitee Pages** → 选分支/目录 → **启动**。
5. 访问：`https://<你的用户名>.gitee.io/<仓库名>/export.html`

> ⚠️ 注意：Gitee Pages 服务近年对**新用户时开时停**（政策调整），如果找不到「Gitee Pages」入口，就用方案 B。

---

## 方案 B：腾讯云 COS（最稳，约几元/年）

1. 注册 https://cloud.tencent.com（需实名）。
2. 开通**对象存储 COS**，创建存储桶（地域选国内，如广州）。
3. 上传 `export.html` 到存储桶。
4. 桶设置 → **基础配置 → 静态网站** → 开启，索引文档填 `export.html`。
5. 桶权限设为**公有读**（这样国内能直接访问）。
6. 访问：静态网站提供的域名（`https://<桶名>.cos.<地域>.myqcloud.com/export.html`）。

> 可选：绑一个 CDN 加速域名，访问更快。

---

## 方案 C：直接发文件（零配置，最省事）

如果只是想**自己/发给朋友在手机上看**，不用建站：

- 把 `export.html` 发到微信 / QQ / 网盘（蓝奏云 / 阿里云盘），对方下载后**浏览器打开**即可。
- 优点：零配置；缺点：不是「在线链接」，是文件下载。

---

## 总结对比

| 方案 | 成本 | 国内速度 | 稳定性 | 是否在线链接 |
|---|---|---|---|---|
| A Gitee Pages | 免费 | 快 | 中（服务时开时停） | ✅ |
| B 腾讯云 COS | ~几元/年 | 快 | 高 | ✅ |
| C 直接发文件 | 免费 | 本地 | 高 | ❌（下载后看） |

**建议**：想长期稳定在线 → 方案 B（腾讯云 COS）；想免费快速试 → 方案 A（Gitee Pages）；只给自己看 → 方案 C。
