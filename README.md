# 知行基础版 Demo

运行 `python server.py`，浏览器打开 `http://127.0.0.1:8765/`。

默认首页已恢复为初始仓库的原始离线前端。
首页尚未连接新增后端接口。
后端接口和独立的 `/connect.html` 模型接入页保留。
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

## 模型接入部署

部署后访问 `/connect.html`，查看模型配置和发起公开问题查询。
服务保留本机接入版的模型适配器，支持两种请求格式。
云端环境不会继承本机凭证。
在 Render 服务的 Environment 页面设置以下变量：

- `LLM_BASE_URL`：模型接口根地址。
- `LLM_MODEL`：模型名称。
- `LLM_API_STYLE`：`openai` 或 `anthropic`。
- `LLM_API_KEY`：密钥，仅保存在云平台环境变量中。

本次未复制本机密钥，也未验证云端真实调用。
知乎检索还需云端安装对应命令并配置 `ZHIHU_CLI_COMMAND`。
未配置时明确提示，不伪造检索证据。

首页来源：用户提供的《知行-后端服务.zip》中的 `web/index.html`。
页面原样保留，标题为“知行 ZhiXing · 智能业务伙伴”。
自带桥接接口与现有服务接口不同，尚未完成联调。
