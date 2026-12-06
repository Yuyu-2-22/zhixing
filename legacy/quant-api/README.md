# 知行量化接口接入包

本包供前后端本地联调。保留魏的模型副本，原压缩包未修改。

## 启动与调用

需要 Python 3，仅使用标准库。在本目录运行：

```powershell
python server.py --port 8765
```

健康检查为 `GET /health`。接口为 `POST /api/quant/market-entry` 和 `POST /api/quant/remittance`。

请求格式为 `{"demo": true, "parameters": {}}`。显式启用演示模式才会读取样例参数。正式输入用 `demo: false`，需提交全部必填参数。前端示例见 `frontend-example.js`，完整响应见两个响应示例文件。

## 参数约定

市场模型字段：`qty` 为销量，`price` 为售价，`cb_fixed`、`cb_var` 为跨境电商固定及单位变动成本。`gt_fixed`、`gt_extra`、`gt_var` 为一般贸易固定、额外合规及单位变动成本。`cb_status`、`gt_status` 为准入状态。`gt_delay` 为可选展示参数，不计入成本。

汇出模型使用 `models/input.csv` 中利润汇出的中文参数名。正式输入需提交全部参数，但不提交历史合成波动率之外的实测字段；波动率统一传 `汇率年波动率`。`单次返工费` 和 `补税概率` 可缺省或传 `null`。其余参数必填，情景上下限也须提交。

金额为人民币元，单价为元每件，销量为件。比例使用小数，例如 6% 输入 `0.06`。市场模型周期为首年。汇出模型天数及年基准分别提交，不混用工作日和自然日。

## 前端展示

响应包含 `status`、`result`、`warnings`、输入快照、计算时间和版本。`success` 仅表示计算成功；`needs_information` 表示信息待补；`blocked` 表示存在金额冲突。业务能否通过仍由业务状态机判断。

市场结果位于 `result.schemes`，包含 `total`、`profit`、`bep` 和 `status`。只有准入“满足”的方案进入正式推荐。`result.recommended` 为空时展示“暂无可推荐方案”。

汇出结果分为 `deterministic`、`scenario_expected` 和 `risk_measure`。三个类别不得相加。缺失值显示“待补充”，不能显示为零。金额冲突时仅展示计算预览。

## 接入边界

等待期资金化暂未开放，避免原模型总成本与利润口径不一致。当前仍是线性成本，不含阶梯成本。合成参数及来源待核验参数均不能写成真实收益。本包不包含消融实验。Agent 与知乎知识的贡献仍待评测。

服务仅监听本机，跨域设置供本地联调。部署时由后端接入项目鉴权并限制来源。当前没有连接前端项目，也没有对外部署。
