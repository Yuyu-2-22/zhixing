"""市场进入量化模型：跨境电商 vs 一般贸易。

纯标准库实现。所有参数从 input.csv 读取；缺失值不自动填零。

口径约定
--------
同一计算周期：首年；同一币种：人民币（CNY）。
固定成本 F = 固定成本 + 额外合规固定成本（后者仅一般贸易有）。
单位变动成本 v 即边际成本。
总成本 TC(Q) = F + v * Q
经营利润  P(Q) = (p - v) * Q - F
盈亏平衡销量 BEP = ceil(F / (p - v))，若 p <= v 则不存在正贡献阈值。
成本无差异点 Q* = (F_gt - F_cb) / (v_cb - v_gt)，需 Q* > 0 且 v_cb != v_gt。

时间成本不进入基准 F：演示参数中的等待期只作展示。若需在情景中计入资金占用，
必须通过 monetize_delay=True 与 capital_rate 显式给出年率，且只计一次，
避免与 remittance-loss-model.py 的滞留利差成本重复计算。
"""

import csv
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_INPUT = os.path.join(HERE, "input.csv")


class MissingParameter(Exception):
    """必需参数缺失或为空。"""


def load_params(path=None):
    """读取 input.csv，返回 {(方案, 参数): {value, unit, source, attr}}。"""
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
                    value = raw  # 文本型字段：准入状态
            out[(row["方案"], row["参数"])] = {
                "value": value,
                "unit": row["单位"],
                "source": row["来源"],
                "attr": row["数据属性"],
            }
    return out


def _value(params, scheme, key):
    item = params.get((scheme, key))
    if item is None:
        raise MissingParameter(f"参数不存在：{scheme}/{key}")
    if item["value"] is None:
        raise MissingParameter(f"参数缺失且未自动补零：{scheme}/{key}")
    return item["value"]


def _status(params, scheme):
    item = params.get((scheme, "准入状态"))
    if item is None or item["value"] is None:
        return "未知"
    return str(item["value"])


def _optional(params, scheme, key):
    item = params.get((scheme, key))
    return item["value"] if item and item["value"] is not None else None


def scenario_params(params, overrides=None):
    """把 params 拆成扁平的情景参数字典，overrides 可覆盖任意键。"""
    flat = {
        "qty": _value(params, "公共", "首年销量"),
        "price": _value(params, "公共", "单件售价"),
        "cb_fixed": _value(params, "跨境电商", "固定成本"),
        "cb_var": _value(params, "跨境电商", "单位变动成本"),
        "gt_fixed": _value(params, "一般贸易", "固定成本"),
        "gt_extra": _value(params, "一般贸易", "额外合规固定成本"),
        "gt_var": _value(params, "一般贸易", "单位变动成本"),
        "gt_delay": _value(params, "一般贸易", "假设等待期"),
        "cb_status": _status(params, "跨境电商"),
        "gt_status": _status(params, "一般贸易"),
        "gt_statutory_days": _optional(params, "一般贸易", "法定审批工作日"),
        "gt_path": _optional(params, "一般贸易", "准入路径"),
        "capital_rate": None,
        "monetize_delay": False,
    }
    if overrides:
        flat.update(overrides)
    return flat


def evaluate(params_or_flat, overrides=None):
    """计算两套渠道的指标与方案比较。

    返回 dict，含 cb / gt 明细、成本无差异点、成本最优、利润最优、可推荐方案。
    """
    p = (
        scenario_params(params_or_flat, overrides)
        if not isinstance(params_or_flat, dict) or "qty" not in params_or_flat
        else dict(params_or_flat)
    )
    if overrides:
        p.update(overrides)

    qty = p["qty"]
    price = p["price"]
    if qty <= 0:
        raise ValueError("首年销量必须为正")
    if price <= 0:
        raise ValueError("单件售价必须为正")

    schemes = {}
    for key, label, fixed_key, extra_key, var_key, status_key, delay_key in (
        ("cb", "跨境电商", "cb_fixed", None, "cb_var", "cb_status", None),
        ("gt", "一般贸易", "gt_fixed", "gt_extra", "gt_var", "gt_status", "gt_delay"),
    ):
        fixed = p[fixed_key] + (p[extra_key] if extra_key else 0.0)
        var = p[var_key]
        margin = price - var
        total = fixed + var * qty
        profit = margin * qty - fixed
        bep = math.ceil(fixed / margin) if margin > 0 else None
        delay_cost = 0.0
        if p.get("monetize_delay") and key == "gt":
            if p.get("capital_rate") is None:
                raise MissingParameter("情景计入等待期资金成本时需给出 capital_rate")
            delay_cost = fixed * p["capital_rate"] * p[delay_key] / 12.0
        schemes[key] = {
            "label": label,
            "fixed": fixed,
            "var": var,
            "marginal": var,
            "margin": margin,
            "total": total,
            "profit": profit - delay_cost,
            "profit_before_delay": profit,
            "delay_cost": delay_cost,
            "bep": bep,
            "unit_fixed": fixed / qty,
            "status": p[status_key],
            "eligible": p[status_key] != "不满足",
        }

    schemes["gt"]["statutory_days"] = p.get("gt_statutory_days")
    schemes["gt"]["path"] = p.get("gt_path")

    cb, gt = schemes["cb"], schemes["gt"]
    denom = cb["var"] - gt["var"]
    q_star = (gt["fixed"] - cb["fixed"]) / denom if denom != 0 else None
    if q_star is not None and q_star <= 0:
        q_star = None

    if abs(cb["total"] - gt["total"]) < 0.005:
        cost_optimal = "无差异"
    else:
        cost_optimal = "跨境电商" if cb["total"] < gt["total"] else "一般贸易"

    candidates = [v for v in schemes.values() if v["eligible"]]
    if not candidates:
        recommended = "无可用方案"
    else:
        best = max(candidates, key=lambda v: v["profit"])
        recommended = best["label"]

    return {
        "schemes": schemes,
        "qty": qty,
        "price": price,
        "indifference_qty": q_star,
        "gt_statutory_days": gt["statutory_days"],
        "gt_path": gt["path"],
        "cost_optimal": cost_optimal,
        "profit_optimal": (
            "无差异"
            if abs(cb["profit"] - gt["profit"]) < 0.005
            else ("跨境电商" if cb["profit"] > gt["profit"] else "一般贸易")
        ),
        "recommended": recommended,
        "notes": [
            "市场规模与利润口径均为首年人民币；不同周期不得直接相加。",
            "基准模型不把等待期折算为资金成本，避免与利润汇出模型的滞留利差成本重复计入。",
            "准入状态为“不满足”的方案单独标记，不进入推荐候选集。",
            "一般贸易法定审批工作日为审批口径，不含检测、补正与现场核查，且不等于自然日。",
        ],
    }


def hand_check():
    """基准样例的手算对照数据。"""
    return {
        "cb": {
            "fixed": 180000.0,
            "var": 76.0,
            "total": 180000.0 + 76.0 * 15000,
            "profit": (120.0 - 76.0) * 15000 - 180000.0,
            "bep": 4091,
        },
        "gt": {
            "fixed": 780000.0 + 180000.0,
            "var": 61.0,
            "total": 780000.0 + 180000.0 + 61.0 * 15000,
            "profit": (120.0 - 61.0) * 15000 - (780000.0 + 180000.0),
            "bep": 16272,
        },
        "indifference_qty": 52000.0,
    }


if __name__ == "__main__":
    params = load_params()
    r = evaluate(params)
    h = hand_check()
    print("市场进入模型 · 基准样例（合成参数）")
    for key in ("cb", "gt"):
        s = r["schemes"][key]
        print(
            f"{s['label']}: F={s['fixed']:,.2f} v={s['var']:,.2f} "
            f"TC={s['total']:,.2f} P={s['profit']:,.2f} "
            f"BEP={s['bep']} 准入={s['status']}"
        )
    print(f"成本无差异点 Q*={r['indifference_qty']:,.0f} 件")
    print(f"成本最优={r['cost_optimal']} 利润最优={r['profit_optimal']} 推荐={r['recommended']}")
    for key in ("cb", "gt"):
        s, e = r["schemes"][key], h[key]
        assert abs(s["total"] - e["total"]) < 0.005
        assert abs(s["profit"] - e["profit"]) < 0.005
        assert s["bep"] == e["bep"]
    assert abs(r["indifference_qty"] - h["indifference_qty"]) < 0.005
    print("手算对照：通过")
