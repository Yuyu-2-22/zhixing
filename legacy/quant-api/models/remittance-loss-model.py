"""利润汇出损失量化模型。

纯标准库实现。把结果分成三类，严禁相加后称为“实际损失”：
  1. 确定成本：参数齐全、按公式直接算出的资金滞留利差成本。
  2. 情景期望损失：单次返工费 / 补税概率缺失，点估计保留空值，只给明确标注的情景区间。
  3. 风险量：汇率 95% 单侧 VaR 与补税最大敞口，是统计量而非已发生损失。

公式与口径
----------
D  = min(拟分红金额, 可分配利润)；决议金额超出审计可分配金额时按上限计算并报警。
利差成本 = D * (r_资金 - r_存款) * 滞留天数 / 年基准天数。
1σ 汇率敞口 = D * sigma * sqrt(敞口天数 / 年基准天数)。
95% VaR  = 1σ 敞口 * z（z=1.645 为正态单侧 95% 分位数）。
返工成本 = 返工次数 * 单次返工费；单次返工费缺失时不填零，区间 = 次数 * [下限, 上限]。
补税敞口 = 补税基数 * 补税率；期望损失 = 敞口 * 补税概率，概率缺失时保留空值，
区间 = 敞口 * [概率下限, 概率上限]。补税概率只作为明确标注的情景输入，
不从知乎帖子数量或点赞数推算。
"""

import csv
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_INPUT = os.path.join(HERE, "input.csv")


class MissingParameter(Exception):
    pass


def load_params(path=None):
    path = path or DEFAULT_INPUT
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            raw = (row.get("数值") or "").strip()
            if raw == "":
                value = None
            else:
                try:
                    value = float(raw)
                except ValueError:
                    value = raw
            out[(row["方案"], row["参数"])] = {
                "value": value,
                "unit": row["单位"],
                "source": row["来源"],
                "attr": row["数据属性"],
            }
    return out


def _value(params, key, overrides=None):
    if overrides and key in overrides:
        v = overrides[key]
    else:
        item = params.get(("利润汇出", key))
        v = item["value"] if item else None
    if v is None:
        raise MissingParameter(f"必需参数缺失且不自动补零：{key}")
    return float(v)


def _optional(params, key, overrides=None):
    if overrides and key in overrides:
        return overrides[key]
    item = params.get(("利润汇出", key))
    return item["value"] if item else None


def evaluate(params, overrides=None):
    """计算汇出损失。overrides 可覆盖任意键，含缺失参数的显式情景值。"""
    audit = _value(params, "可分配利润", overrides)
    board = _value(params, "拟分红金额", overrides)
    conflict = board - audit
    D = min(board, audit)  # 以审计确认金额为上限

    days = _value(params, "滞留天数", overrides)
    year_days = _value(params, "年基准天数", overrides)
    rc = _value(params, "资金成本率", overrides)
    rd = _value(params, "存款收益率", overrides)
    # 实测波动率优先；合成值仅作历史对照。覆写时以显式传入为准。
    if overrides and "汇率年波动率" in overrides:
        sigma = float(overrides["汇率年波动率"])
        sigma_source = "情景覆写"
    else:
        measured = params.get(("利润汇出", "汇率年波动率_实测"))
        if measured and measured["value"] is not None:
            sigma = float(measured["value"])
            sigma_source = "实测：EUR_CNY_1Y 周度收益标准差×√52"
        else:
            sigma = _value(params, "汇率年波动率", overrides)
            sigma_source = "合成演示参数"
    fx_days = _value(params, "汇率敞口天数", overrides)
    z = _value(params, "VaR置信水平z", overrides)

    tax_base = _value(params, "补税基数", overrides)
    tax_rate = _value(params, "补税率", overrides)
    rework_count = _value(params, "返工次数", overrides)

    rework_fee = _optional(params, "单次返工费", overrides)
    fee_low = _value(params, "单次返工费情景下限", overrides)
    fee_high = _value(params, "单次返工费情景上限", overrides)
    tax_p = _optional(params, "补税概率", overrides)
    p_low = _value(params, "补税概率情景下限", overrides)
    p_high = _value(params, "补税概率情景上限", overrides)

    if year_days <= 0:
        raise ValueError("年基准天数必须为正")
    if days < 0 or fx_days < 0:
        raise ValueError("天数不得为负")
    if not (0 <= p_low <= p_high <= 1):
        raise ValueError("补税概率情景区间须在 0 到 1 之间")
    if not (0 <= fee_low <= fee_high):
        raise ValueError("返工费情景区间下界不得大于上界")

    spread = rc - rd
    retention_cost = D * spread * days / year_days
    sigma_1 = D * sigma * math.sqrt(fx_days / year_days)
    var_95 = sigma_1 * z

    rework_point = None if rework_fee is None else rework_count * float(rework_fee)
    rework_low = rework_count * fee_low
    rework_high = rework_count * fee_high

    tax_exposure = tax_base * tax_rate
    tax_point = None if tax_p is None else tax_exposure * float(tax_p)
    tax_low = tax_exposure * p_low
    tax_high = tax_exposure * p_high

    return {
        "base_amount": D,
        "conflict": conflict,
        "conflict_note": (
            f"拟分红金额超出审计可分配金额 {conflict:,.2f} 元；按可分配利润上限计算，"
            "须人工修订决议后复核"
            if conflict > 0.005
            else "拟分红金额未超过可分配利润"
        ),
        "annual_basis_days": year_days,
        "rate_spread": spread,
        "sigma": sigma,
        "sigma_source": sigma_source,
        "deterministic": [
            {
                "项目": "资金滞留利差成本",
                "数值": retention_cost,
                "单位": "元",
                "公式": "D * (r资金 - r存款) * 滞留天数 / 年基准天数",
            }
        ],
        "scenario_expected": [
            {
                "项目": "材料返工成本",
                "点估计": rework_point,
                "区间": [rework_low, rework_high],
                "单位": "元",
                "缺失原因": "单次返工费未提供" if rework_fee is None else None,
                "公式": "返工次数 * 单次返工费",
            },
            {
                "项目": "补税期望损失",
                "点估计": tax_point,
                "区间": [tax_low, tax_high],
                "单位": "元",
                "缺失原因": "补税概率未提供" if tax_p is None else None,
                "公式": "补税基数 * 补税率 * 补税概率",
            },
        ],
        "risk_measure": [
            {
                "项目": "汇率95%单侧VaR",
                "数值": var_95,
                "单位": "元",
                "公式": "D * sigma * sqrt(敞口天数/年基准天数) * z",
            },
            {
                "项目": "补税最大敞口",
                "数值": tax_exposure,
                "单位": "元",
                "公式": "补税基数 * 补税率",
            },
        ],
        "fx_sigma_1": sigma_1,
        "tax_exposure": tax_exposure,
        "summable": False,
        "notes": [
            "确定成本、情景期望损失与风险量三类口径不同，不得相加后称为实际损失。",
            f"汇率波动率当前取 {sigma:.4f}，来源：{sigma_source}。",
            "收益率、波动率与天数统一按年基准 365 天折算；r资金与r存款同期同口径。",
            "补税概率仅为明确标注的情景输入，不从知乎帖子数量或点赞数推算。",
            "单次返工费与补税概率缺失时保留空值；区间来自显式标注的合成情景假设。",
        ],
    }


def hand_check():
    """基准样例的手算对照。"""
    D = 10000000.0
    retention = D * (0.06 - 0.015) * 90 / 365
    tax_exposure = D * 0.10
    sigma = 0.0525
    var95 = D * sigma * math.sqrt(90 / 365) * 1.645
    return {
        "D": D,
        "retention_cost": retention,
        "tax_exposure": tax_exposure,
        "sigma": sigma,
        "var95": var95,
        "rework_low": 2 * 2000,
        "rework_high": 2 * 8000,
        "tax_low": tax_exposure * 0.05,
        "tax_high": tax_exposure * 0.20,
    }


if __name__ == "__main__":
    params = load_params()
    r = evaluate(params)
    h = hand_check()
    print("利润汇出损失模型 · 基准样例（含实测波动率）")
    print(f"计算基数 D={r['base_amount']:,.2f} 元；{r['conflict_note']}")
    print(f"汇率波动率={r['sigma']:.4f}，来源：{r['sigma_source']}")
    for item in r["deterministic"]:
        print(f"[确定成本] {item['项目']} = {item['数值']:,.2f} 元")
    for item in r["scenario_expected"]:
        low, high = item["区间"]
        point = "缺失" if item["点估计"] is None else f"{item['点估计']:,.2f}"
        print(
            f"[情景期望损失] {item['项目']} 点估计={point} "
            f"情景区间=[{low:,.2f}, {high:,.2f}] 元"
        )
    for item in r["risk_measure"]:
        print(f"[风险量] {item['项目']} = {item['数值']:,.2f} 元")
    assert abs(r["base_amount"] - h["D"]) < 0.005
    assert abs(r["deterministic"][0]["数值"] - h["retention_cost"]) < 0.005
    assert abs(r["tax_exposure"] - h["tax_exposure"]) < 0.005
    assert abs(r["sigma"] - h["sigma"]) < 0.000001
    assert abs(r["risk_measure"][0]["数值"] - h["var95"]) < 0.005
    assert r["scenario_expected"][0]["点估计"] is None
    assert r["scenario_expected"][1]["点估计"] is None
    print("手算对照：通过；缺失参数保持空值，未自动补零")
