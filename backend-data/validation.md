# 数据采集验证报告 (Validation Report)

**采集与验证时间**: `2026-12-05T05:52:00Z`  
**SQLite 数据库总表数**: `10` 张表（按不同口径严格分表，未混用单位与范围，已建立唯一索引防止重复入库）

## 1. 实际尝试的地址与验证结果

| 数据源 | 尝试地址 / 接口 | 结果 | 实测条数 / 记录 | 说明与限制 |
| :--- | :--- | :--- | :--- | :--- |
| Google Finance 汇率 | `google_finance:get_currency_info` (USD/EUR/JPY/GBP/HKD/SGD -> CNY) | **成功** | **350 条** (6个1年期+1个5年期) | 直接返回真实历史序列与涨跌幅，已全部入库 `fx_rates` |
| 中国银行 LPR 历史表 | `https://www.bankofchina.com/fimarkets/lilv/fd32/201310/t20131031_2591219.html` | **成功** | **176 条** (88期 1Y+5Y+) | 覆盖 2019-08-20 至 2026-11-20，已入库 `interest_rates` |
| 欧洲央行关键利率 | `https://www.ecb.europa.eu/stats/policy_and_exchange_rates/key_ecb_interest_rates/html/index.en.html` | **成功** | **19 条** | 覆盖 2022-09-14 至 2026-09-16 存款便利利率，已入库 `interest_rates` |
| 美联储 FOMC & FRED SOFR | `https://www.federalreserve.gov/newsevents/pressreleases/monetary20261028a.htm` & `https://fred.stlouisfed.org/series/SOFR` | **成功** | **7 条** | 含 2026-10-28 利率区间(3.75%-4.00%)及 SOFR 日度值 |
| 上海航运交易所 CICFI/CCFI/SCFI | `https://www.sse.net.cn/index/singleIndex?indexType=cicfi` (及 `ccfi`/`scfi`) | **成功** | **27 条** | 通过 `google:browse` 实测抓取完整表格，已入库 `freight_indices` |
| 海关总署进口重点商品量值表 | `http://gszgs.customs.gov.cn/customs/2026-01/14/article_2026012219105917345.html` | **成功** | **6 条** | 提取“美容化妆品及洗护用品”2022-2025量值，已入库 `trade_imports_cn` |
| 世界银行 LPI 2023 (中国) | `https://lpi.worldbank.org/en/home` (及公开报告引用) | **成功** | **7 条** | 总分3.7及海关3.3等6分项，已入库 `lpi_benchmarks` |
| 税制/时限/官方收费/协定/案例 | 税务总局、财政部、药监局、市场监管总局、外交部、福建司法厅、天健华成、华税 | **成功** | **38 条** | 分表入库 `tariff_tax_rules`(4)、`regulatory_timelines`(11)、`service_fee_schedules`(13)、`tax_treaty_dividends`(8)、`repatriation_cases`(2) |
| UN Comtrade Preview API | `https://comtradeapi.un.org/public/v1/preview/C/A/HS?...` | **环境受限** | 0 条 (已写采集脚本) | `google:browse` 对纯 API URL 触发策略拦截 (`POLICY_DECISION_DENY`)，且沙箱 VM 禁用了出网权限；已在 `collectors/collect_un_comtrade.py` 提供可复跑代码 |
| ECB SDMX / BIS SDMX / World Bank API | `https://data-api.ecb.europa.eu/...`, `https://stats.bis.org/...`, `https://api.worldbank.org/...` | **环境受限** | 0 条 (已写采集脚本) | 同上：`google:browse` 策略拦截纯 API 端点，沙箱 VM 无出网权限；已改用其他官方渠道补齐同类数据，并在 `collectors/` 保留批量接口脚本 |

## 2. 数据库表结构与样本条数核查

执行 `sqlite3 database.sqlite` 核查结果如下：
- `fx_rates`: **350 条**
- `interest_rates`: **202 条**
- `freight_indices`: **27 条**
- `trade_imports_cn`: **6 条**
- `lpi_benchmarks`: **7 条**
- `tariff_tax_rules`: **4 条**
- `regulatory_timelines`: **11 条**
- `service_fee_schedules`: **13 条**
- `tax_treaty_dividends`: **8 条**
- `repatriation_cases`: **2 条**

**总计有效入库记录**: **630 条**

## 3. 质量检查结果 (Automated QA)
1. **来源链接完整性**: 全库 10 张表 `source_url` 缺失数为 **0**（100% 可溯源）。
2. **汇率序列范围核查 (`fx_rates`)**:
   - `EUR_CNY_1Y`: 50 条，日期 `2025-12-05` 至 `2026-12-04`，区间 `[7.225965, 8.285177]`
   - `GBP_CNY_1Y`: 50 条，日期 `2025-12-05` 至 `2026-12-04`，区间 `[8.665841, 9.511318]`
   - `HKD_CNY_1Y`: 50 条，日期 `2025-12-05` 至 `2026-12-04`，区间 `[0.849009, 0.908099]`
   - `JPY_CNY_1Y`: 50 条，日期 `2025-12-05` 至 `2026-12-04`，区间 `[0.041333, 0.0455]`
   - `SGD_CNY_1Y`: 50 条，日期 `2025-12-05` 至 `2026-12-04`，区间 `[5.147901, 5.473593]`
   - `USD_CNY_1Y`: 50 条，日期 `2025-12-05` 至 `2026-12-04`，区间 `[6.661, 7.0696]`
   - `USD_CNY_5Y`: 50 条，日期 `2021-12-04` 至 `2026-11-28`，区间 `[6.3242, 7.3005]`
3. **贸易方向隔离**: `freight_indices` 中明确区分 `CICFI`（Import to China）与 `CCFI/SCFI`（Export from China），防止将出口运价指数误用于海外商品进口模型。
4. **口径分表与幂等性**: 政府定价收费与第三方参考报价通过 `price_nature` 字段严格区分；`fx_rates`、`interest_rates`、`freight_indices`、`trade_imports_cn`、`lpi_benchmarks` 已建立唯一索引，重复运行 `collectors/` 不会产生脏数据或重复行。
