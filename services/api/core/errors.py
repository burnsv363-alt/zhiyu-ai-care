"""业务异常 → HTTP 状态码映射（main.py 注册 handler）。"""


class AuthError(Exception):
    """401：未登录 / 会话失效 / 凭据错误。"""


class ForbiddenError(Exception):
    """403：角色越权 / 账号锁定。"""


class ConflictError(Exception):
    """409：状态冲突（如关键动词未回读就想确认）。"""