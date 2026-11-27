# URLShot — URL Shortener API

A small but production-minded URL shortener built with FastAPI, backed by zero-infrastructure SQLite storage.

![CI](https://github.com/pixel24-0/urlshot/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![FastAPI](https://img.shields.io/badge/framework-FastAPI-009688)
![License](https://img.shields.io/badge/license-MIT-blue)

## Features

- Short 7-character codes generated from `secrets.token_urlsafe` (collision-retried)
- Optional custom aliases validated with `^[A-Za-z0-9_-]{3,30}$`
- Click analytics for every short link
- Optional link expiry (1-365 days) stored as ISO-8601 UTC timestamps
- Zero-config persistence: a single SQLite file, no services to run

## Quick start

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

By default the data lives in `urlshot.db` next to the `app` package; set the
`URLSHOT_DB` environment variable to choose another file.

Shorten a link:

```bash
curl -X POST http://127.0.0.1:8000/api/shorten \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://example.com"}'
```

## API reference

| Method | Path                | Body / Query                                                           | Success response          |
|--------|---------------------|------------------------------------------------------------------------|---------------------------|
| POST   | `/api/shorten`      | JSON: `{"url": str, "custom_alias": str?, "expires_in_days": 1-365?}`  | `201` ShortenOut          |
| GET    | `/{code}`           | -                                                                      | `307` redirect to target  |
| GET    | `/api/stats/{code}` | -                                                                      | `200` StatsOut            |
| GET    | `/health`           | -                                                                      | `200` `{"status": "ok"}`  |

Errors use FastAPI's default shape `{"detail": "..."}`: 404 for unknown or
expired links, 409 when an alias is already taken, 422 for invalid input.

## Examples (curl)

### Create a short link

```bash
$ curl -s -X POST http://127.0.0.1:8000/api/shorten \
    -H 'Content-Type: application/json' \
    -d '{"url": "https://example.com/docs/getting-started"}'

{"code":"kX9mQ2t","short_url":"http://127.0.0.1:8000/kX9mQ2t","url":"https://example.com/docs/getting-started","expires_at":null}
```

### Custom alias with expiry

```bash
$ curl -s -X POST http://127.0.0.1:8000/api/shorten \
    -H 'Content-Type: application/json' \
    -d '{"url": "https://example.com/sale", "custom_alias": "summer-sale", "expires_in_days": 7}'

{"code":"summer-sale","short_url":"http://127.0.0.1:8000/summer-sale","url":"https://example.com/sale","expires_at":"2026-02-15T10:30:00.123456+00:00"}
```

### Follow the short link

```bash
$ curl -s -i http://127.0.0.1:8000/kX9mQ2t

HTTP/1.1 307 Temporary Redirect
location: https://example.com/docs/getting-started
```

### Click stats

```bash
$ curl -s http://127.0.0.1:8000/api/stats/kX9mQ2t

{"code":"kX9mQ2t","url":"https://example.com/docs/getting-started","clicks":1,"created_at":"2026-02-08T10:29:41.123456+00:00","expires_at":null}
```

### Health check

```bash
$ curl -s http://127.0.0.1:8000/health

{"status":"ok"}
```

## Testing

```bash
pip install -r requirements.txt
pytest -q
```

The suite runs against a throwaway SQLite database (see `conftest.py`), so it
never touches your real `urlshot.db`.

## Project structure

```text
urlshot/
├── .github/
│   └── workflows/
│       └── ci.yml          # GitHub Actions: pytest on Python 3.11 / 3.12
├── app/
│   ├── __init__.py
│   ├── db.py               # SQLite storage layer (thread-safe writes)
│   ├── main.py             # FastAPI routes and validation
│   └── tests/
│       ├── __init__.py
│       └── test_api.py     # End-to-end API tests
├── conftest.py             # Points tests at a temporary database
├── .gitignore
├── LICENSE
├── README.md
└── requirements.txt
```

## Design notes

- **Why SQLite plus a lock:** the goal is a service you can run anywhere with
  no database server. Each operation opens a short-lived connection, and a
  module-level `threading.Lock` serialises writes so concurrent FastAPI
  threadpool workers cannot interleave read-modify-write sequences. SQLite's
  own file locking keeps the data correct even across processes.
- **Code generation:** random codes come from `secrets.token_urlsafe(6)`
  sliced to 7 URL-safe characters and are retried on the (rare) collision.
  Custom aliases are checked against a strict regex before insertion, and
  uniqueness is enforced by the table's primary key.
- **Expiry model:** `expires_in_days` is converted to an absolute ISO-8601
  UTC timestamp at creation time. Redirects treat expired links exactly like
  missing ones (404), and `purge_expired()` can sweep old rows on demand.
  ISO-8601 UTC strings compare chronologically as plain text, which keeps the
  purge logic simple.

## Roadmap

- Per-IP rate limiting
- User accounts with private link dashboards
- Redis cache in front of lookups for hot codes
- Click history (timestamp, referrer, user agent)

## License

MIT — URLShot contributors. See [LICENSE](LICENSE).

## مستندات فارسی

- **معرفی:** URLShot یک کوتاه‌کننده لینک کوچک اما با استانداردهای تولیدی است که با FastAPI ساخته شده و داده‌های خود را در یک فایل SQLite ذخیره می‌کند.
- **امکانات:** ساخت کد کوتاه تصادفی، انتخاب نام دلخواه برای لینک، شمارش کلیک‌ها، امکان تعیین تاریخ انقضا تا ۳۶۵ روز و راه‌اندازی بدون هیچ تنظیمات اضافه.
- **اجرا:** ابتدا دستور `pip install -r requirements.txt` را اجرا کنید، سپس سرور را با `uvicorn app.main:app --reload` راه‌اندازی کنید.
- **تست:** تست‌ها روی یک پایگاه‌داده موقت اجرا می‌شوند؛ کافی است در ریشه پروژه دستور `pytest -q` را اجرا کنید.
- **نکات طراحی:** عملیات نوشتن با یک قفل threading سری می‌شوند، کدها با ماژول secrets ساخته می‌شوند و تاریخ انقضا به‌صورت رشته ISO-8601 UTC ذخیره می‌شود.
- **مجوز:** این پروژه تحت مجوز MIT منتشر شده و متعلق به پروژه URLShot است.
