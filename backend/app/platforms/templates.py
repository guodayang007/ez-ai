"""各平台的编排模板（首次启动时作为草稿导入）。

页面定位依据公开页面结构编写，平台改版频繁，发布前必须用“模拟运行”逐步核实。
平台差异只体现在这里的定位与跳转，执行器本身不包含平台续费逻辑。
"""

STRIPE_CARD_FRAME = "iframe[title*='card' i], iframe[name^='__privateStripeFrame']"


def _login(prefix: str, email_target: dict, password_target: dict, continue_name: str, after: str) -> list[dict]:
    return [
        {"id": f"{prefix}-email", "type": "fill", "name": "填写登录邮箱", "target": email_target,
         "value_from": "account.email"},
        {"id": f"{prefix}-continue", "type": "click", "name": "继续", "target": {"role": "button", "name": continue_name}},
        {"id": f"{prefix}-password", "type": "fill", "name": "填写登录密码", "target": password_target,
         "value_from": "account.password"},
        {"id": f"{prefix}-submit", "type": "click", "name": "提交登录", "target": {"role": "button", "name": continue_name}},
        {"id": f"{prefix}-challenge", "type": "branch", "name": "是否出现验证码/新设备验证",
         "condition": {"text": "verify"}, "then": f"{prefix}-human", "else": after},
        {"id": f"{prefix}-human", "type": "human_checkpoint", "name": "人工处理登录验证",
         "message": "平台要求额外验证（验证码/新设备/可疑登录）。请在打开的浏览器窗口中完成验证后点击“继续执行”。",
         "next": after},
    ]


def _stripe_checkout(prefix: str, decline_retry_to: str) -> list[dict]:
    frame = {"frame": STRIPE_CARD_FRAME}
    return [
        {"id": f"{prefix}-wait", "type": "wait_for", "name": "等待结账表单", "timeout_ms": 30000,
         "condition": {"visible": {"placeholder": "1234 1234 1234 1234", **frame}}},
        {"id": f"{prefix}-number", "type": "fill", "name": "填写卡号",
         "target": {"placeholder": "1234 1234 1234 1234", **frame}, "value_from": "payment_method.number"},
        {"id": f"{prefix}-exp", "type": "fill", "name": "填写有效期",
         "target": {"placeholder": "MM / YY", **frame}, "value_from": "payment_method.exp"},
        {"id": f"{prefix}-cvc", "type": "fill", "name": "填写 CVC",
         "target": {"placeholder": "CVC", **frame}, "value_from": "payment_method.cvv"},
        {"id": f"{prefix}-name", "type": "fill", "name": "填写持卡人",
         "target": {"label": "Cardholder name"}, "value_from": "payment_method.holder"},
        {"id": f"{prefix}-postal", "type": "fill", "name": "填写邮编",
         "target": {"label": "ZIP"}, "value_from": "payment_method.postal_code"},
        {"id": f"{prefix}-evidence", "type": "screenshot", "name": "保存提交前截图"},
        {"id": f"{prefix}-submit", "type": "payment_submit", "name": "提交付款",
         "target": {"role": "button", "name": "Subscribe"},
         "success": {"text": "Thanks for subscribing"},
         "declined": {"text": "Your card was declined"},
         "on_declined": decline_retry_to},
    ]


# ChatGPT 结账页（chatgpt.com/checkout/...）里的 Stripe Payment Element / Address Element
CHATGPT_PAY_FRAME = "iframe[title='Secure payment input frame']"
CHATGPT_ADDRESS_FRAME = "iframe[title*='address' i]"
GET_PLUS = {"role": "button", "name": "Get Plus"}

CHATGPT = {
    "name": "ChatGPT Plus 订阅（Session 登录）",
    "platform": "chatgpt",
    "description": "用传入的 ChatGPT Session 免登录，从方案页进入 Plus 结账并付款（登录后页面定位待用真实 Session 核实）",
    "price": 120,
    "definition": {
        "inputs": ["session", "payment_method_id"],
        "session_type": "chatgpt",
        "steps": [
            # 执行器打开浏览器时已写入 Session，并通过 /api/auth/session 确认登录有效
            {"id": "open", "type": "navigate", "name": "打开 ChatGPT", "url": "https://chatgpt.com/"},
            {"id": "logged-in", "type": "assert", "name": "确认已登录", "timeout_ms": 5000,
             "condition": {"not": {"visible": {"role": "button", "name": "Log in"}}},
             "message": "Session 未生效：页面仍显示登录按钮"},
            {"id": "pricing", "type": "navigate", "name": "打开方案页", "url": "https://chatgpt.com/#pricing"},
            {"id": "plans", "type": "wait_for", "name": "等待方案列表", "timeout_ms": 30000,
             "condition": {"any": [{"visible": GET_PLUS}, {"visible": {"role": "button", "name": "Get Pro"}},
                                   {"visible": {"role": "button", "name": "Upgrade to Pro"}}]}},
            {"id": "plan-check", "type": "assert", "name": "检查是否需要购买", "timeout_ms": 3000,
             "condition": {"visible": GET_PLUS},
             "on_false": {"action": "finish"}, "message": "没有“Get Plus”按钮：当前已是 Plus 或更高方案，无需付款"},
            {"id": "upgrade", "type": "click", "name": "选择 Plus", "target": GET_PLUS},
            {"id": "checkout", "type": "wait_for", "name": "等待结账页", "timeout_ms": 45000,
             "condition": {"visible": {"placeholder": "1234 1234 1234 1234", "frame": CHATGPT_PAY_FRAME}}},
            {"id": "card", "type": "fill", "name": "填写卡号",
             "target": {"placeholder": "1234 1234 1234 1234", "frame": CHATGPT_PAY_FRAME},
             "value_from": "payment_method.number"},
            {"id": "exp", "type": "fill", "name": "填写有效期",
             "target": {"placeholder": "MM / YY", "frame": CHATGPT_PAY_FRAME}, "value_from": "payment_method.exp"},
            {"id": "cvc", "type": "fill", "name": "填写 CVC",
             "target": {"placeholder": "CVC", "frame": CHATGPT_PAY_FRAME}, "value_from": "payment_method.cvv"},
            # 账单地址字段随国家/地区变化，缺失时跳过
            {"id": "name", "type": "fill", "name": "填写持卡人", "optional": True,
             "target": {"label": "Full name", "frame": CHATGPT_ADDRESS_FRAME}, "value_from": "payment_method.holder"},
            {"id": "line1", "type": "fill", "name": "填写地址", "optional": True,
             "target": {"label": "Address line 1", "frame": CHATGPT_ADDRESS_FRAME},
             "value_from": "payment_method.address_line1"},
            {"id": "city", "type": "fill", "name": "填写城市", "optional": True,
             "target": {"label": "City", "frame": CHATGPT_ADDRESS_FRAME}, "value_from": "payment_method.city"},
            {"id": "postal", "type": "fill", "name": "填写邮编", "optional": True,
             "target": {"label": "ZIP", "frame": CHATGPT_ADDRESS_FRAME}, "value_from": "payment_method.postal_code"},
            {"id": "evidence", "type": "screenshot", "name": "保存提交前截图"},
            # 结果等待 3 分钟：出现 3D Secure 验证时可在浏览器窗口中人工完成
            {"id": "submit", "type": "payment_submit", "name": "提交付款",
             "target": {"role": "button", "name": "Subscribe"}, "result_timeout_ms": 180000,
             "success": {"any": [{"url_contains": "checkout_success"}, {"text": "Welcome to ChatGPT Plus"},
                                 {"text": "Thanks for subscribing"}, {"text": "You're now on Plus"}]},
             "declined": {"any": [{"text": "card was declined"}, {"text": "card has been declined"},
                                  {"text": "insufficient funds"}]},
             "on_declined": "card"},
            {"id": "done", "type": "screenshot", "name": "保存结果截图"},
        ],
    },
}

CLAUDE = {
    "name": "Claude Pro 订阅续费",
    "platform": "claude",
    "description": "检查订阅状态，通过 Stripe 结账续费并解绑银行卡（模板，定位待核实）",
    "price": 100,
    "definition": {
        "inputs": ["account_id", "payment_method_id"],
        "steps": [
            {"id": "open", "type": "navigate", "name": "打开账单设置", "url": "https://claude.ai/settings/billing"},
            {"id": "login-check", "type": "branch", "name": "检查登录状态",
             "condition": {"url_contains": "/login"}, "then": "login-email", "else": "plan-check"},
            *_login("login", {"placeholder": "Enter your email"}, {"label": "Password"}, "Continue", "plan-check"),
            {"id": "plan-check", "type": "assert", "name": "检查当前订阅状态",
             "condition": {"visible": {"role": "button", "name": "Upgrade"}},
             "on_false": {"action": "finish"}, "message": "订阅仍有效，无需付款"},
            {"id": "upgrade", "type": "click", "name": "开始续订", "target": {"role": "button", "name": "Upgrade"}},
            *_stripe_checkout("pay", "upgrade"),
            {"id": "manage", "type": "navigate", "name": "返回账单设置", "url": "https://claude.ai/settings/billing"},
            {"id": "unbind", "type": "payment_method_remove", "name": "解绑并核验支付方式",
             "target": {"role": "button", "name": "Remove"}, "confirm_target": {"role": "button", "name": "Remove card"},
             "verify_removed": {"not": {"text": "•••• "}}},
            {"id": "done", "type": "screenshot", "name": "保存结果截图"},
        ],
    },
}

GEMINI = {
    "name": "Gemini（Google AI Pro）续订",
    "platform": "gemini",
    "description": "通过 Google One / Google Payments 续订并核实结果（模板，定位待核实；Google 登录常触发人工验证）",
    "price": 90,
    "definition": {
        "inputs": ["account_id", "payment_method_id"],
        "steps": [
            {"id": "open", "type": "navigate", "name": "打开 Google One 方案页", "url": "https://one.google.com/plans"},
            {"id": "login-check", "type": "branch", "name": "检查登录状态",
             "condition": {"url_contains": "accounts.google.com"}, "then": "login-email", "else": "plan-check"},
            *_login("login", {"label": "Email or phone"}, {"label": "Enter your password"}, "Next", "plan-check"),
            {"id": "plan-check", "type": "assert", "name": "检查当前订阅状态",
             "condition": {"not": {"text": "Current plan"}},
             "on_false": {"action": "finish"}, "message": "订阅仍有效，无需付款"},
            {"id": "subscribe", "type": "click", "name": "选择 AI Pro", "target": {"role": "button", "name": "Get AI Pro"}},
            {"id": "wait-gpay", "type": "wait_for", "name": "等待 Google Payments",
             "condition": {"visible": {"label": "Card number", "frame": "iframe[name^='ucc-']"}}},
            {"id": "number", "type": "fill", "name": "填写卡号",
             "target": {"label": "Card number", "frame": "iframe[name^='ucc-']"}, "value_from": "payment_method.number"},
            {"id": "exp", "type": "fill", "name": "填写有效期",
             "target": {"label": "MM/YY", "frame": "iframe[name^='ucc-']"}, "value_from": "payment_method.exp"},
            {"id": "cvc", "type": "fill", "name": "填写安全码",
             "target": {"label": "Security code", "frame": "iframe[name^='ucc-']"}, "value_from": "payment_method.cvv"},
            {"id": "submit", "type": "payment_submit", "name": "提交付款",
             "target": {"role": "button", "name": "Subscribe"},
             "success": {"text": "You're subscribed"}, "declined": {"text": "card was declined"},
             "on_declined": "subscribe"},
            {"id": "manage", "type": "navigate", "name": "打开付款方式",
             "url": "https://payments.google.com/gp/w/home/paymentmethods"},
            {"id": "unbind", "type": "payment_method_remove", "name": "解绑并核验支付方式",
             "target": {"role": "button", "name": "Remove"}, "confirm_target": {"role": "button", "name": "Remove"},
             "verify_removed": {"text": "Payment method removed"}},
            {"id": "done", "type": "screenshot", "name": "保存结果截图"},
        ],
    },
}

TEMPLATES = [CHATGPT, CLAUDE, GEMINI]
