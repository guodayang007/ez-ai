"""编排定义（版本化 JSON）的结构说明与静态校验。"""
from typing import Any

INPUTS = {"account_id", "payment_method_id", "session"}
SESSION_TYPES = {"chatgpt": "ChatGPT", "cookies": "通用 cookie"}
VALUE_FROM = {
    "account.email", "account.password",
    "payment_method.number", "payment_method.exp_month", "payment_method.exp_year", "payment_method.exp",
    "payment_method.cvv", "payment_method.holder", "payment_method.postal_code", "payment_method.country",
    "payment_method.address_line1", "payment_method.city",
}
TARGET_KEYS = {"role", "label", "placeholder", "text", "css"}
CONDITION_KEYS = {"visible", "text", "url_contains", "not", "any"}

STEP_TYPES: dict[str, dict[str, Any]] = {
    "navigate": {"label": "打开网址", "description": "打开指定页面", "protected": False},
    "click": {"label": "点击元素", "description": "点击页面元素", "protected": False},
    "fill": {"label": "填写输入框", "description": "填写固定值或安全变量引用", "protected": False},
    "wait_for": {"label": "等待", "description": "等待页面元素或状态出现", "protected": False},
    "assert": {"label": "检查", "description": "检查页面状态，不满足时失败、结束或跳转", "protected": False},
    "branch": {"label": "分支", "description": "按条件跳转到不同步骤", "protected": False},
    "screenshot": {"label": "截图", "description": "保存当前页面证据，敏感输入自动遮罩", "protected": False},
    "human_checkpoint": {"label": "人工检查点", "description": "暂停执行，等待用户处理后继续", "protected": False},
    "payment_submit": {"label": "提交付款", "description": "受保护的付款提交：提交前持久化状态，结果不明时停止",
                       "protected": True},
    "payment_method_remove": {"label": "解绑支付方式", "description": "付款成功后删除并核验平台保存的付款方式",
                              "protected": True},
}


def step_types() -> list[dict]:
    return [{"type": key, **meta} for key, meta in STEP_TYPES.items()]


def _check_target(target: Any, where: str, errors: list[str]) -> None:
    if not isinstance(target, dict):
        errors.append(f"{where}：需要配置元素定位")
        return
    keys = TARGET_KEYS & target.keys()
    if len(keys) != 1:
        errors.append(f"{where}：元素定位需要且只能使用一种方式（role/label/placeholder/text/css）")
        return
    key = next(iter(keys))
    if not isinstance(target[key], str) or not target[key].strip():
        errors.append(f"{where}：定位值不能为空")
    if key == "role" and "name" in target and not isinstance(target["name"], str):
        errors.append(f"{where}：role 的 name 必须是文字")
    if "frame" in target and (not isinstance(target["frame"], str) or not target["frame"].strip()):
        errors.append(f"{where}：frame 必须是 CSS 选择器")


def _check_condition(cond: Any, where: str, errors: list[str], depth: int = 0) -> None:
    if not isinstance(cond, dict) or len(CONDITION_KEYS & cond.keys()) != 1:
        errors.append(f"{where}：条件需要且只能是 visible/text/url_contains/not/any 之一")
        return
    if depth > 3:
        errors.append(f"{where}：条件嵌套过深")
        return
    if "visible" in cond:
        _check_target(cond["visible"], where, errors)
    elif "not" in cond:
        _check_condition(cond["not"], where, errors, depth + 1)
    elif "any" in cond:
        if not isinstance(cond["any"], list) or not 1 <= len(cond["any"]) <= 6:
            errors.append(f"{where}：any 需要 1–6 个条件")
        else:
            for sub in cond["any"]:
                _check_condition(sub, where, errors, depth + 1)
    else:
        value = cond.get("text", cond.get("url_contains"))
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{where}：条件文字不能为空")


def validate_definition(definition: Any) -> list[str]:
    if not isinstance(definition, dict):
        return ["编排定义必须是对象"]
    errors: list[str] = []
    inputs = definition.get("inputs", [])
    if not isinstance(inputs, list) or any(i not in INPUTS for i in inputs):
        errors.append("输入参数只能是 account_id / payment_method_id / session")
        inputs = []
    if "session" in inputs and definition.get("session_type") not in SESSION_TYPES:
        errors.append("使用 session 输入时需要设置 session_type（" + " / ".join(SESSION_TYPES) + "）")
    if "session" not in inputs and "session_type" in definition:
        errors.append("设置了 session_type 但没有声明 session 输入")
    steps = definition.get("steps")
    if not isinstance(steps, list) or not steps:
        return errors + ["至少需要配置一个执行步骤"]

    ids: list[str] = []
    for step in steps:
        if isinstance(step, dict) and isinstance(step.get("id"), str) and step["id"].strip():
            ids.append(step["id"])
    id_set = set(ids)
    if len(ids) != len(id_set):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        errors.append("步骤 id 重复：" + "、".join(dupes))

    def ref(value: Any, where: str, allow_empty: bool = True) -> None:
        if value in (None, "") and allow_empty:
            return
        if value not in id_set:
            errors.append(f"{where}：跳转目标步骤不存在（{value}）")

    submit_at: list[int] = []
    remove_at: list[int] = []
    for index, step in enumerate(steps):
        where = f"第 {index + 1} 步"
        if not isinstance(step, dict):
            errors.append(f"{where}必须是对象")
            continue
        step_type = step.get("type")
        if not isinstance(step.get("id"), str) or not step["id"].strip():
            errors.append(f"{where}缺少 id")
        else:
            where = f"{where}（{step['id']}）"
        if step_type not in STEP_TYPES:
            errors.append(f"{where}：步骤类型无效")
            continue
        if "timeout_ms" in step and (not isinstance(step["timeout_ms"], int) or not 100 <= step["timeout_ms"] <= 600000):
            errors.append(f"{where}：超时时间需在 100–600000 毫秒之间")
        ref(step.get("next"), where)

        if step_type == "navigate":
            if not str(step.get("url", "")).startswith(("https://", "http://")):
                errors.append(f"{where}：需要有效 URL")
        elif step_type == "click":
            _check_target(step.get("target"), where, errors)
        elif step_type == "fill":
            _check_target(step.get("target"), where, errors)
            has_value, has_ref = "value" in step, "value_from" in step
            if has_value == has_ref:
                errors.append(f"{where}：value 与 value_from 需要且只能填一个")
            elif has_ref:
                source = step["value_from"]
                if source not in VALUE_FROM:
                    errors.append(f"{where}：未知的安全变量引用 {source}")
                elif source.startswith("account.") and "account_id" not in inputs:
                    errors.append(f"{where}：引用账号资料需要声明输入参数 account_id")
                elif source.startswith("payment_method.") and "payment_method_id" not in inputs:
                    errors.append(f"{where}：引用支付资料需要声明输入参数 payment_method_id")
            elif not isinstance(step["value"], str):
                errors.append(f"{where}：value 必须是文字")
            if "optional" in step and not isinstance(step["optional"], bool):
                errors.append(f"{where}：optional 必须是 true/false")
        elif step_type == "wait_for":
            _check_condition(step.get("condition"), where, errors)
        elif step_type == "assert":
            _check_condition(step.get("condition"), where, errors)
            on_false = step.get("on_false", {"action": "fail"})
            action = on_false.get("action") if isinstance(on_false, dict) else None
            if action not in ("fail", "finish", "goto"):
                errors.append(f"{where}：不满足时的处理需为 fail/finish/goto")
            elif action == "goto":
                ref(on_false.get("step"), where, allow_empty=False)
        elif step_type == "branch":
            _check_condition(step.get("condition"), where, errors)
            ref(step.get("then"), where)
            ref(step.get("else"), where)
        elif step_type == "screenshot":
            for mask in step.get("mask", []) or []:
                _check_target(mask, where + " 遮罩", errors)
        elif step_type == "human_checkpoint":
            if not str(step.get("message", "")).strip():
                errors.append(f"{where}：需要填写给用户的处理说明")
        elif step_type == "payment_submit":
            submit_at.append(index)
            _check_target(step.get("target"), where, errors)
            _check_condition(step.get("success"), where + " 成功判定", errors)
            _check_condition(step.get("declined"), where + " 拒付判定", errors)
            ref(step.get("on_declined"), where)
            if step.get("on_declined") and step["on_declined"] in id_set:
                if ids.index(step["on_declined"]) >= index:
                    errors.append(f"{where}：换卡分支需要跳回付款提交之前的步骤")
            if "payment_method_id" not in inputs:
                errors.append(f"{where}：付款步骤需要声明输入参数 payment_method_id")
        elif step_type == "payment_method_remove":
            remove_at.append(index)
            _check_target(step.get("target"), where, errors)
            if "confirm_target" in step:
                _check_target(step["confirm_target"], where + " 确认按钮", errors)
            _check_condition(step.get("verify_removed"), where + " 解绑核验", errors)

    if len(submit_at) > 1:
        errors.append("一个流程最多包含一个付款提交步骤")
    if remove_at and not submit_at:
        errors.append("解绑步骤需要配合付款提交步骤使用")
    if submit_at and remove_at and min(remove_at) < submit_at[0]:
        errors.append("解绑步骤必须放在付款提交之后")
    return errors
