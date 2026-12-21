"""The one error the domain modules raise for a request they refuse; the API answers it as an HTTP error."""


class Refused(Exception):
    """A refused request: status is the HTTP status, detail the message (or a dict) the page shows."""

    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status
        self.detail = detail
