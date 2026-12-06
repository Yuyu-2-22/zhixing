# 知行 ZhiXing 数据采集器 (Collectors)

## 依赖安装
```bash
pip install -r requirements.txt
```

## 运行说明
所有脚本均支持 `--mode live`（联网实时抓取官方API/网页）和 `--mode sample`（离线读取 `../samples/` 验证解析与入库逻辑）。
> 注：当前沙箱环境禁用了虚拟机出网权限（`execute_bash` 无法访问公网），因此本次已在 `samples/` 中保存通过工具实测获取的真实样本，并使用 `--mode sample` 完成全量解析与 SQLite 入库验证。在具备公网权限的服务器或本地环境中，直接运行 `--mode live` 即可批量更新。

```bash
python3 collect_fx_frankfurter_ecb.py --mode sample --db ../database.sqlite
python3 collect_bis_rates.py --mode sample --db ../database.sqlite
python3 collect_un_comtrade.py --mode sample
python3 collect_worldbank_lpi.py --mode sample
python3 collect_sse_freight.py --mode sample
```
