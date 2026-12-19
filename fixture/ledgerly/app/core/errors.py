"""Every error the app raises is an AppError with a stable code."""


class AppError(Exception):
    code = "app_error"
    status = 500

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class NotFound(AppError):
    code = "not_found"
    status = 404


class Invalid(AppError):
    code = "invalid"
    status = 422


class Conflict(AppError):
    code = "conflict"
    status = 409
