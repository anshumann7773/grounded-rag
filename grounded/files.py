"""Downloads that survive a short refusal, and otherwise end in a message a person can act on."""

import time

import httpx

WAITS = (2, 10, 30)  # Seconds before each new try
BUSY = {429, 500, 502, 503, 504}


class DownloadError(RuntimeError):
    """A file could not be downloaded."""

    def __init__(self, url: str, problem: str, status: int | None = None):
        super().__init__(f"Could not download from {httpx.URL(url).host}: {problem}. Try again in a few minutes.")
        self.status = status


def get(url: str, params: dict | None = None) -> bytes:
    for wait in (*WAITS, None):
        try:
            return httpx.get(url, params=params, follow_redirects=True, timeout=180).raise_for_status().content
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            failure = DownloadError(url, f"it answered with error {status}", status)
            if status not in BUSY:
                break
        except httpx.TransportError as error:
            failure = DownloadError(url, f"the connection failed ({type(error).__name__})")
        if wait:
            time.sleep(wait)
    raise failure
