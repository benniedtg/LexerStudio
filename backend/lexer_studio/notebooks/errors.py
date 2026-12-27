"""What a notebook request is refused with."""


class NotebookError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message

    @classmethod
    def invalid(cls, message: str, code: str = "invalid_request") -> "NotebookError":
        return cls(400, code, message)

    @classmethod
    def not_found(cls, message: str) -> "NotebookError":
        return cls(404, "not_found", message)
