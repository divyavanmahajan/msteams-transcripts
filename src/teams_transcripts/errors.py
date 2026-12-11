"""Exception types raised by the package."""
from __future__ import annotations


class TranscriptError(Exception):
    """Something went wrong that the user can act on.

    The command line catches this and prints the message without a traceback,
    so messages should read as advice, not as internal state.
    """


class RequestFailed(TranscriptError):
    """A Teams or SharePoint request failed with an HTTP status.

    ``transient`` is true for rate limiting and server errors: trying again
    later can succeed, so a scan reports the meeting as not checked instead of
    treating it as one without a transcript.
    """

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status

    @property
    def transient(self) -> bool:
        return self.status == 429 or self.status >= 500
