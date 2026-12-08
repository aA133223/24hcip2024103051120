"""服务层异常：视图层只负责把异常翻译成页面提示或 JSON。"""


class ServiceError(Exception):
    def __init__(self, message, status=400, code="bad_request", extra=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.extra = extra or {}


class NicknameTaken(ServiceError):
    def __init__(self, message="昵称已被占用，请换一个"):
        super().__init__(message, status=409, code="nickname_taken")


class RateLimited(ServiceError):
    def __init__(self, message, retry_after):
        super().__init__(
            message,
            status=429,
            code="rate_limited",
            extra={"retry_after": retry_after},
        )
        self.retry_after = retry_after


class StorageUnavailable(ServiceError):
    def __init__(self, message="存储不可用，请稍后再试"):
        super().__init__(message, status=503, code="storage_unavailable")
