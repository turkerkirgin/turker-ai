"""Errors that are safe to show to the user.

`code` is a translation key in static/i18n/*.json (prefixed with "err."); `params`
fills the placeholders in that text.
"""


class AppError(Exception):
    def __init__(self, code: str, status: int = 400, **params):
        super().__init__(code)
        self.code = code
        self.status = status
        self.params = {key: str(value) for key, value in params.items()}

    def as_dict(self) -> dict:
        return {"code": self.code, "params": self.params}


class NotFound(AppError):
    def __init__(self, what: str = "item"):
        super().__init__("not_found", 404, what=what)
