"""HTTPS-only, allowlisted, SSRF-hardened JSON HTTP client using Python stdlib."""

from __future__ import annotations

import ipaddress
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any, Callable, Dict, FrozenSet, Iterable, Optional, Tuple, Union

ALLOWED_PUBLIC_HOSTS: FrozenSet[str] = frozenset(
    {
        "www.find-tender.service.gov.uk",
        "search.worldbank.org",
    }
)

DEFAULT_USER_AGENT: str = (
    "GlobalTenderRadarMCP/0.1 (+https://github.com/public-procurement-ocds)"
)
MAX_RESPONSE_BYTES: int = 10 * 1024 * 1024  # 10 MiB hard memory safety cap
RETRYABLE_HTTP_STATUSES: FrozenSet[int] = frozenset({429, 500, 502, 503, 504})

_BLOCKED_V4_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),       # Unspecified / current network
    ipaddress.ip_network("10.0.0.0/8"),      # RFC 1918 private LAN
    ipaddress.ip_network("100.64.0.0/10"),   # CGNAT shared address space
    ipaddress.ip_network("127.0.0.0/8"),     # Loopback
    ipaddress.ip_network("169.254.0.0/16"),  # Link-local / Cloud IMDS metadata
    ipaddress.ip_network("172.16.0.0/12"),   # RFC 1918 private LAN
    ipaddress.ip_network("192.168.0.0/16"),  # RFC 1918 private LAN
    ipaddress.ip_network("224.0.0.0/4"),     # Multicast
    ipaddress.ip_network("240.0.0.0/4"),     # Reserved / broadcast
)
_BLOCKED_V6_NETWORKS = (
    ipaddress.ip_network("::/128"),          # Unspecified
    ipaddress.ip_network("::1/128"),         # Loopback
    ipaddress.ip_network("fc00::/7"),        # Unique local address (ULA)
    ipaddress.ip_network("fe80::/10"),       # Link-local
    ipaddress.ip_network("ff00::/8"),        # Multicast
)
_METADATA_IPS = frozenset({"169.254.169.254", "169.254.170.2", "fd00:ec2::254"})


class FetchError(RuntimeError):
    """Raised when an upstream official procurement API call fails."""


class SSRFBlockedError(FetchError):
    """Raised when a URL violates HTTPS, host allowlist, or public IP checks."""


def _is_non_public_ip(ip_text: str) -> bool:
    """Return True if the IP belongs to loopback, private LAN, CGNAT, link-local, or metadata ranges."""
    cleaned = ip_text.split("%", 1)[0].strip()
    if cleaned in _METADATA_IPS:
        return True
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return True

    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped

    if isinstance(addr, ipaddress.IPv4Address):
        return any(addr in net for net in _BLOCKED_V4_NETWORKS)
    return any(addr in net for net in _BLOCKED_V6_NETWORKS)


def _default_dns_resolver(hostname: str, port: int) -> Iterable[str]:
    infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos if info and info[4]]


def validate_public_https_url(
    url: str,
    allowed_hosts: FrozenSet[str] = ALLOWED_PUBLIC_HOSTS,
    resolve_dns: bool = True,
    dns_resolver: Callable[[str, int], Iterable[str]] = _default_dns_resolver,
) -> str:
    """Strictly validate that a URL is HTTPS, on an allowlisted official host, and resolves to public IPs."""
    if not isinstance(url, str) or not url.strip():
        raise SSRFBlockedError("Empty URL is not allowed.")

    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme.lower() != "https":
        raise SSRFBlockedError(
            f"Only HTTPS URLs are permitted; got scheme '{parsed.scheme}'."
        )
    if parsed.username is not None or parsed.password is not None:
        raise SSRFBlockedError("Embedded URL credentials are not permitted.")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFBlockedError("URL must contain a valid hostname.")

    # Reject raw IP literals unconditionally.
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise SSRFBlockedError(f"Direct IP literal access is blocked: {hostname}")

    if parsed.port is not None and parsed.port != 443:
        raise SSRFBlockedError(f"Non-443 HTTPS port is blocked: {parsed.port}")

    if hostname not in allowed_hosts:
        raise SSRFBlockedError(
            f"Host '{hostname}' is not in the official public procurement allowlist."
        )

    if resolve_dns:
        try:
            resolved_ips = list(dns_resolver(hostname, 443))
        except OSError as exc:
            raise FetchError(f"DNS resolution failed for {hostname}: {exc}") from exc
        if not resolved_ips:
            raise SSRFBlockedError(f"DNS returned no addresses for {hostname}.")
        for ip_text in resolved_ips:
            if _is_non_public_ip(ip_text):
                raise SSRFBlockedError(
                    f"Resolved non-public/SSRF IP address '{ip_text}' for host '{hostname}'."
                )

    return url.strip()


class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every HTTP redirect destination against the SSRF allowlist."""

    def __init__(
        self,
        allowed_hosts: FrozenSet[str],
        dns_resolver: Callable[[str, int], Iterable[str]],
    ) -> None:
        super().__init__()
        self._allowed_hosts = allowed_hosts
        self._dns_resolver = dns_resolver

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        target = urllib.parse.urljoin(req.full_url, newurl)
        validate_public_https_url(
            target,
            allowed_hosts=self._allowed_hosts,
            resolve_dns=True,
            dns_resolver=self._dns_resolver,
        )
        return super().redirect_request(req, fp, code, msg, headers, target)


def _decode_bounded_response(raw: bytes, content_encoding: str, max_bytes: int, url: str) -> bytes:
    """Safely decompress gzip/deflate responses while enforcing a hard memory ceiling."""
    enc = (content_encoding or "").strip().lower()
    if "gzip" in enc or (len(raw) >= 2 and raw[:2] == b"\x1f\x8b"):
        decomp = zlib.decompressobj(16 + zlib.MAX_WBITS)
    elif "deflate" in enc:
        decomp = zlib.decompressobj(zlib.MAX_WBITS)
    else:
        return raw

    out = bytearray()
    chunk_size = 65536
    view = memoryview(raw)
    try:
        for offset in range(0, len(view), chunk_size):
            piece = decomp.decompress(view[offset : offset + chunk_size], max_bytes - len(out) + 1)
            out.extend(piece)
            if len(out) > max_bytes or decomp.unconsumed_tail:
                raise FetchError(f"Decompressed response from {url} exceeded {max_bytes} bytes.")
        tail = decomp.flush(max_bytes - len(out) + 1)
        out.extend(tail)
        if len(out) > max_bytes:
            raise FetchError(f"Decompressed response from {url} exceeded {max_bytes} bytes.")
        return bytes(out)
    except zlib.error as exc:
        raise FetchError(f"Failed decompressing {enc or 'gzip'} payload from {url}: {exc}") from exc


class SafeHttpFetcher:
    """Retry-capable, SSRF-protected JSON fetcher for official public APIs."""

    def __init__(
        self,
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.75,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
        allowed_hosts: FrozenSet[str] = ALLOWED_PUBLIC_HOSTS,
        user_agent: str = DEFAULT_USER_AGENT,
        dns_resolver: Callable[[str, int], Iterable[str]] = _default_dns_resolver,
        sleep_fn: Callable[[float], None] = time.sleep,
        opener_factory: Optional[Callable[[], urllib.request.OpenerDirector]] = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, int(max_retries))
        self.backoff_seconds = max(0.0, float(backoff_seconds))
        self.max_response_bytes = max(1024, int(max_response_bytes))
        self.allowed_hosts = allowed_hosts
        self.user_agent = user_agent
        self._dns_resolver = dns_resolver
        self._sleep = sleep_fn
        self._opener_factory = opener_factory

    def _build_opener(self) -> urllib.request.OpenerDirector:
        if self._opener_factory is not None:
            return self._opener_factory()
        redirect_handler = _AllowlistedRedirectHandler(
            allowed_hosts=self.allowed_hosts,
            dns_resolver=self._dns_resolver,
        )
        return urllib.request.build_opener(redirect_handler)

    def get_json(self, url: str) -> Union[Dict[str, Any], Any]:
        """Fetch and decode JSON from an allowlisted HTTPS procurement API endpoint."""
        safe_url = validate_public_https_url(
            url,
            allowed_hosts=self.allowed_hosts,
            resolve_dns=True,
            dns_resolver=self._dns_resolver,
        )
        opener = self._build_opener()
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                safe_url,
                headers={
                    "Accept": "application/json",
                    "Accept-Encoding": "gzip, deflate",
                    "User-Agent": self.user_agent,
                },
                method="GET",
            )
            try:
                with opener.open(req, timeout=self.timeout_seconds) as resp:
                    body = resp.read(self.max_response_bytes + 1)
                    if len(body) > self.max_response_bytes:
                        raise FetchError(
                            f"Response from {safe_url} exceeded {self.max_response_bytes} bytes."
                        )
                    resp_headers = getattr(resp, "headers", None)
                    encoding = resp_headers.get("Content-Encoding", "") if resp_headers else ""
                    decoded = _decode_bounded_response(body, encoding, self.max_response_bytes, safe_url)
                    text = decoded.decode("utf-8", errors="replace")
                    try:
                        return json.loads(text)
                    except json.JSONDecodeError as exc:
                        raise FetchError(
                            f"Invalid JSON payload from {safe_url}: {exc}"
                        ) from exc
            except SSRFBlockedError:
                raise
            except urllib.error.HTTPError as exc:
                status = getattr(exc, "code", 0)
                if status in RETRYABLE_HTTP_STATUSES and attempt < self.max_retries:
                    retry_after = self._parse_retry_after(exc.headers)
                    delay = (
                        retry_after
                        if retry_after is not None
                        else self.backoff_seconds * (2**attempt)
                    )
                    self._sleep(min(delay, 5.0))
                    last_error = exc
                    continue
                raise FetchError(
                    f"HTTP {status} from {safe_url}: {exc.reason}"
                ) from exc
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                if attempt < self.max_retries:
                    self._sleep(min(self.backoff_seconds * (2**attempt), 5.0))
                    last_error = exc
                    continue
                raise FetchError(f"Network error calling {safe_url}: {exc}") from exc

        raise FetchError(f"Failed fetching {safe_url}: {last_error}")

    @staticmethod
    def _parse_retry_after(headers: Any) -> Optional[float]:
        if not headers:
            return None
        raw = headers.get("Retry-After")
        if raw is None:
            return None
        try:
            value = float(str(raw).strip())
            if value >= 0:
                return value
        except ValueError:
            return None
        return None
