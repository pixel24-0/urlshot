"""URLShot -- a small, production-minded URL shortener built with FastAPI.

Design summary:

- Storage is stdlib sqlite3 (see ``app.db``): one file on disk, no external
  services, and writes serialised with a ``threading.Lock``.
- Codes are 7 characters drawn from ``secrets.token_urlsafe`` and retried on
  the rare collision; custom aliases are validated with a strict regex and
  uniqueness is enforced by the table's primary key.
- Expiry is stored as an absolute ISO-8601 UTC timestamp derived from an
  optional ``expires_in_days``; expired links answer 404 just like missing
  ones and can be swept with ``db.purge_expired()``.
- ``GET /{code}`` intentionally uses a 307 redirect so HTTP clients preserve
  the original request method.
"""

from __future__ import annotations

import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from . import db

ALIAS_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,30}$")
_CODE_ATTEMPTS = 5


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialise the storage layer once when the application starts."""
    db.init_db()
    yield


app = FastAPI(
    title="URLShot",
    description="A small but production-minded URL shortener API.",
    version="1.0.0",
    lifespan=lifespan,
)


class ShortenIn(BaseModel):
    url: str
    custom_alias: str | None = None
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class ShortenOut(BaseModel):
    code: str
    short_url: str
    url: str
    expires_at: str | None = None


class StatsOut(BaseModel):
    code: str
    url: str
    clicks: int
    created_at: str
    expires_at: str | None = None


def _is_expired(link: dict) -> bool:
    expires_at = link.get("expires_at")
    if not expires_at:
        return False
    try:
        expiry = datetime.fromisoformat(expires_at)
    except ValueError:
        return True
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return expiry <= datetime.now(timezone.utc)


def _generate_code() -> str:
    # token_urlsafe(6) yields 8 URL-safe characters; slice down to 7.
    return secrets.token_urlsafe(6)[:7]


@app.post("/api/shorten", response_model=ShortenOut, status_code=201)
def shorten_link(payload: ShortenIn, request: Request) -> ShortenOut:
    url = payload.url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status_code=422, detail="url must be a valid http(s) URL"
        )

    now = datetime.now(timezone.utc)
    expires_at = None
    if payload.expires_in_days is not None:
        expires_at = (now + timedelta(days=payload.expires_in_days)).isoformat()

    if payload.custom_alias is not None:
        if not ALIAS_PATTERN.fullmatch(payload.custom_alias):
            raise HTTPException(
                status_code=422,
                detail="alias must be 3-30 characters of A-Z a-z 0-9 _ -",
            )
        code = payload.custom_alias
    else:
        code = None
        for _ in range(_CODE_ATTEMPTS):
            candidate = _generate_code()
            if db.get_link(candidate) is None:
                code = candidate
                break
        if code is None:
            raise HTTPException(
                status_code=503, detail="could not allocate a free code"
            )

    try:
        db.create_link(code, url, now.isoformat(), expires_at)
    except ValueError:
        raise HTTPException(
            status_code=409, detail="alias already taken"
        ) from None

    return ShortenOut(
        code=code,
        short_url=str(request.base_url) + code,
        url=url,
        expires_at=expires_at,
    )


@app.get("/api/stats/{code}", response_model=StatsOut)
def link_stats(code: str) -> StatsOut:
    link = db.get_link(code)
    if link is None:
        raise HTTPException(status_code=404, detail="link not found")
    return StatsOut(
        code=link["code"],
        url=link["url"],
        clicks=link["clicks"],
        created_at=link["created_at"],
        expires_at=link["expires_at"],
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/{code}")
def redirect_to_target(code: str):
    link = db.get_link(code)
    if link is None or _is_expired(link):
        raise HTTPException(
            status_code=404, detail="link not found or expired"
        )
    db.increment_clicks(code)
    return RedirectResponse(url=link["url"], status_code=307)
