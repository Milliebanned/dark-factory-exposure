"""Refusals, each carrying the status and code the HTTP answer uses."""


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    def body(self):
        return {"error": {"code": self.code, "message": self.message}}


def invalid(message="validation failed"):
    return ApiError(422, "validation_failed", message)


def not_found(message="not found"):
    return ApiError(404, "not_found", message)


def conflict(code, message=None):
    return ApiError(409, code, message or code.replace("_", " "))
