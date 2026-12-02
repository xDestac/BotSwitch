from __future__ import annotations

import gzip
import hashlib
import json
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from dataclasses import dataclass
from http.cookiejar import CookieJar
from pathlib import Path

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

BLOCK_TITLES = (
    "just a moment",
    "attention required",
    "access denied",
    "pardon our interruption",
    "robot check",
    "are you a human",
    "request blocked",
)

BLOCK_BODY = (
    "cf-browser-verification",
    "cf_chl_opt",
    "captcha-delivery",
    "datadome",
    "px-captcha",
    "request unsuccessful. incapsula",
)


class FetchError(Exception):
    pass


class StoreBlocked(FetchError):
    """La tienda devolvio proteccion anti-bot o 403/429/503."""


class RobotsDisallowed(FetchError):
    """robots.txt no permite consultar esa URL."""


@dataclass
class Response:
    url: str
    status: int
    text: str
    from_cache: bool = False
    final_url: str = ""

    @property
    def effective_url(self) -> str:
        return self.final_url or self.url

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


def _looks_blocked(status: int, text: str) -> bool:
    if status in (401, 403, 429, 503):
        return True
    low = (text or "")[:20000].lower()
    if len(text or "") < 8000:
        if any(marker in low for marker in BLOCK_BODY):
            return True
        title = re.search(r"<title[^>]*>(.*?)</title>", low, re.S)
        if title and any(t in title.group(1) for t in BLOCK_TITLES):
            return True
    return False


def _decode(raw: bytes, content_type: str | None) -> str:
    charset = None
    if content_type:
        match = re.search(r"charset=([\w-]+)", content_type, re.I)
        if match:
            charset = match.group(1)
    if not charset:
        head = raw[:4096].decode("ascii", errors="ignore")
        match = re.search(r"charset=[\"']?([\w-]+)", head, re.I)
        if match:
            charset = match.group(1)
    for candidate in filter(None, [charset, "utf-8", "cp1252"]):
        try:
            return raw.decode(candidate)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


class HttpClient:
    """Cliente HTTP thread-safe con rate-limit por dominio, robots.txt y cache."""

    def __init__(
        self,
        timeout: float = 18.0,
        retries: int = 2,
        delay: float = 0.8,
        cache_dir: Path | None = None,
        cache_ttl: int = 600,
        respect_robots: bool = True,
        user_agent: str = DEFAULT_UA,
    ) -> None:
        self.timeout = timeout
        self.retries = max(0, retries)
        self.delay = max(0.0, delay)
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.cache_ttl = cache_ttl
        self.respect_robots = respect_robots
        self.user_agent = user_agent or DEFAULT_UA
        self._lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._cookies = CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._cookies))
        if self.cache_dir:
            (self.cache_dir / "http").mkdir(parents=True, exist_ok=True)

    def _host_lock(self, host: str) -> threading.Lock:
        with self._lock:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = threading.Lock()
                self._host_locks[host] = lock
            return lock

    def _cache_path(self, url: str) -> Path | None:
        if not self.cache_dir or self.cache_ttl <= 0:
            return None
        key = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return self.cache_dir / "http" / (key + ".json")

    def _read_cache(self, url: str) -> Response | None:
        path = self._cache_path(url)
        if not path or not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if payload.get("url") != url:
            return None
        if time.time() - float(payload.get("ts", 0)) > self.cache_ttl:
            return None
        return Response(
            url=url,
            status=int(payload.get("status", 200)),
            text=payload.get("text", ""),
            from_cache=True,
            final_url=payload.get("final_url", ""),
        )

    def _write_cache(self, url: str, status: int, text: str, final_url: str = "") -> None:
        path = self._cache_path(url)
        if not path:
            return
        try:
            path.write_text(
                json.dumps(
                    {"url": url, "status": status, "text": text, "ts": time.time(), "final_url": final_url},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    def _robots_for(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        parts = urllib.parse.urlsplit(url)
        root = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            if root in self._robots:
                return self._robots[root]
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(root + "/robots.txt")
        try:
            resp = self._request(root + "/robots.txt", accept="text/plain")
            if resp.status in (401, 403):
                parser.disallow_all = True
            elif resp.status >= 400:
                parser.allow_all = True
            else:
                parser.parse(resp.text.splitlines())
        except FetchError:
            parser.allow_all = True
        with self._lock:
            self._robots[root] = parser
        return parser

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parser = self._robots_for(url)
        return True if parser is None else parser.can_fetch(self.user_agent, url)

    def _throttle(self, url: str) -> None:
        host = urllib.parse.urlsplit(url).netloc
        with self._host_lock(host):
            last = self._last_request.get(host)
            if last is not None:
                wait = self.delay - (time.monotonic() - last)
                if wait > 0:
                    time.sleep(wait + random.uniform(0, 0.12))
            self._last_request[host] = time.monotonic()

    def _request_raw(self, url: str, accept: str) -> tuple[int, bytes, str | None, str]:
        errors: list[str] = []
        for attempt in range(self.retries + 1):
            self._throttle(url)
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": self.user_agent,
                    "Accept": accept,
                    "Accept-Language": "es-ES,es;q=0.9,en;q=0.7",
                    "Accept-Encoding": "gzip, deflate",
                },
            )
            try:
                with self._opener.open(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    final_url = resp.geturl() or ""
                    status = int(resp.status)
                    ctype = resp.headers.get("Content-Type")
                    encoding = (resp.headers.get("Content-Encoding") or "").lower()
            except urllib.error.HTTPError as exc:
                raw = exc.read() if hasattr(exc, "read") else b""
                final_url = getattr(exc, "url", "") or ""
                status = int(exc.code)
                ctype = exc.headers.get("Content-Type") if exc.headers else None
                encoding = (exc.headers.get("Content-Encoding") if exc.headers else "") or ""
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                errors.append(str(exc))
                if attempt < self.retries:
                    time.sleep(1.0 * (2 ** attempt) + random.uniform(0, 0.3))
                    continue
                raise FetchError(f"Error de red en {url.split('?')[0]}: {exc}") from exc

            if encoding == "gzip":
                try:
                    raw = gzip.decompress(raw)
                except OSError:
                    pass
            elif encoding == "deflate":
                try:
                    raw = zlib.decompress(raw)
                except zlib.error:
                    pass

            if status in (429, 500, 502, 503, 504) and attempt < self.retries:
                time.sleep(1.2 * (2 ** attempt) + random.uniform(0, 0.4))
                continue
            return status, raw, ctype, ("" if final_url == url else final_url)
        raise FetchError(f"Fallos repetidos en {url}: {'; '.join(errors)}")

    def _request(self, url: str, accept: str = "text/html,application/xhtml+xml") -> Response:
        status, raw, ctype, final_url = self._request_raw(url, accept)
        return Response(url=url, status=status, text=_decode(raw, ctype), final_url=final_url)

    def get(
        self,
        url: str,
        *,
        accept: str = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        check_robots: bool = True,
        use_cache: bool = True,
        allow_blocked: bool = False,
    ) -> Response:
        if use_cache:
            cached = self._read_cache(url)
            if cached is not None:
                return cached
        if check_robots and not self.allowed(url):
            raise RobotsDisallowed("robots.txt no permite " + url)
        resp = self._request(url, accept=accept)
        if not allow_blocked and _looks_blocked(resp.status, resp.text):
            raise StoreBlocked(f"Bloqueo anti-bot o HTTP {resp.status} en {url}")
        if use_cache and resp.ok:
            self._write_cache(url, resp.status, resp.text, resp.final_url)
        return resp

    def get_bytes(self, url: str) -> bytes:
        status, raw, _, _ = self._request_raw(url, "*/*")
        if status >= 400:
            raise FetchError(f"HTTP {status} descargando {url.split('?')[0]}")
        return raw

    def get_json(self, url: str, **kwargs) -> object:
        kwargs.setdefault("accept", "application/json, text/plain, */*")
        resp = self.get(url, **kwargs)
        return json.loads(resp.text)
