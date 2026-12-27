"""What a split request is refused with."""


class SplitError(Exception):
    """`extra` goes into the error object as it is: the issues of the categories."""

    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra

    @classmethod
    def invalid(cls, message: str) -> "SplitError":
        return cls(422, "invalid_request", message)
