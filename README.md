# 知行基础版 Demo

运行 `python server.py`，浏览器打开 `http://127.0.0.1:8765/`。

沿用原页面布局与入口，新增企业档案和方向、市场切换。
支持本地资料检索、只读数据筛选、通用测算和当前报告导出。
切换市场后清除旧结果，不沿用入华税费参数。
原离线演示保留在 `/original-demo.html`。

看山未配置，查询接口明确返回不可用。
当前公开资料为脱敏筛选副本，范围见 PUBLICATION-NOTES.md。
运行测试：`python -m unittest discover -s tests -v`。

## 公网部署

[使用 Render 部署](https://render.com/deploy?repo=https://github.com/Yuyu-2-22/zhixing)

登录后使用仓库中的 `render.yaml` 创建免费服务。
服务部署成功后，平台提供 HTTPS 公网地址。
免费实例可能休眠，重启后临时档案会清空。
本服务供演示使用，请勿提交真实敏感资料。
公网部署需实际完成后才能确认访问地址。
