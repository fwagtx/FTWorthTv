"""HTTP helpers: one shared session with retries, polite User-Agent, and safe downloads."""
from __future__ import annotations

import logging
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import MaxRetryError, ResponseError
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

DEFAULT_UA = "FTWorthTv/0.1 (+https://github.com/fwagtx/FTWorthTv; automated local news page)"
_session: requests.Session | None = None

RETRY_AFTER_MAX_S = 10.0    # the longest Retry-After a request waits out before trying again


class PoliteRetry(Retry):
    """A server's Retry-After is waited out only when it is short. Dec 17, render 970: Openverse's anonymous search quota
    (10 a day) answered a photo search with 429 and "Retry-After: 57636" (16 hours); urllib3 slept that long inside the one
    request, no budget or timeout could stop it, and the job hit its 15-minute limit with nothing pushed. A longer wait fails
    the request at once (requests raises RetryError, which the callers already catch); the next run asks again."""

    def increment(self, method=None, url=None, response=None, error=None, _pool=None, _stacktrace=None):
        if response is not None:
            try:
                wait = self.get_retry_after(response)
            except Exception:                  # an unreadable Retry-After is no reason to wait
                wait = None
            if wait is not None and wait > RETRY_AFTER_MAX_S:
                raise MaxRetryError(_pool, url, ResponseError(f"{response.status} asks to retry after {wait:.0f} s"))
        return super().increment(method, url, response, error, _pool, _stacktrace)


def session() -> requests.Session:
    global _session
    if _session is None:
        s = requests.Session()
        retry = PoliteRetry(total=3, backoff_factor=0.8, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=frozenset(["GET", "HEAD"]))
        s.mount("https://", HTTPAdapter(max_retries=retry))
        s.mount("http://", HTTPAdapter(max_retries=retry))
        s.headers["User-Agent"] = DEFAULT_UA
        _session = s
    return _session


_quick: requests.Session | None = None


def quick_session() -> requests.Session:
    """For feeds polled every half hour: one retry for a 5xx, none for a read timeout. A host that tarpits datacenter
    addresses (the Star-Telegram) cost each render 100 s under the default four tries of 25 s; the next run tries again."""
    global _quick
    if _quick is None:
        s = requests.Session()
        retry = PoliteRetry(total=1, read=0, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=frozenset(["GET", "HEAD"]))
        s.mount("https://", HTTPAdapter(max_retries=retry))
        s.mount("http://", HTTPAdapter(max_retries=retry))
        s.headers["User-Agent"] = DEFAULT_UA
        _quick = s
    return _quick


def get(url: str, *, params: dict | None = None, headers: dict | None = None, timeout: int | tuple[int, int] = 25,
        quick: bool = False) -> requests.Response:
    resp = (quick_session() if quick else session()).get(url, params=params, headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp


def get_json(url: str, *, params: dict | None = None, headers: dict | None = None, timeout: int | tuple[int, int] = 25,
             quick: bool = False):
    resp = get(url, params=params, headers=headers, timeout=timeout, quick=quick)
    return resp.json()


def download(url: str, dest: Path, *, max_bytes: int = 20_000_000, allowed_prefixes: tuple[str, ...] = ("image/",),
             headers: dict | None = None, timeout: int = 40) -> Path:
    """Stream a file to disk, refusing anything that is not an image (or too big)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with session().get(url, stream=True, headers=headers, timeout=timeout) as resp:
        resp.raise_for_status()
        ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if allowed_prefixes and not any(ctype.startswith(p) for p in allowed_prefixes):
            raise ValueError(f"unexpected content-type {ctype!r} for {url}")
        size = 0
        with open(dest, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=65536):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError(f"download exceeds {max_bytes} bytes: {url}")
                fh.write(chunk)
    return dest
