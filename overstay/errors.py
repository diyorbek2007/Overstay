"""Errors raised for input that cannot be processed."""


class InputError(ValueError):
    """Structurally invalid input.

    This is different from valid evidence that contains uncertainty: uncertainty
    produces a VERIFY decision, while an InputError produces no decision at all.
    Messages name the field or line and never repeat raw evidence values.
    """

    def __init__(self, message: str, where: str = ""):
        self.message = message
        self.where = where
        super().__init__(f"{where}: {message}" if where else message)
