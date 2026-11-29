"""Download a picture from a user-supplied link, safely.

The server making requests to addresses typed by users is a classic attack (SSRF):
someone could point it at internal services or cloud metadata (169.254.169.254).
Defences, each tested:

  * only http/https, only ports 80/443, no user:password@ in the link
  * the host name is resolved by us and EVERY resulting address must be public
  * the connection is pinned to the address we validated, so a DNS answer that
    changes between "check" and "connect" (DNS rebinding) cannot redirect us
  * redirects are followed manually (max 3) and each hop goes through the same checks
  * hard limits on size and total time; only image content is accepted
"""

import http.client
import ipaddress
import socket
import ssl
import time
from urllib.parse import urljoin, urlsplit

from utils.images import MAX_BYTES

MAX_REDIRECTS = 3
TOTAL_TIMEOUT = 10  # seconds for the whole download
CONNECT_TIMEOUT = 5
USER_AGENT = (
    "Mozilla/5.0 (compatible; MenuXpert-ImageImport/1.0; +https://menuxpert.example)"
)


class FetchError(ValueError):
    """The link could not be used. The message is safe to show to users."""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if getattr(ip, "ipv4_mapped", None):  # ::ffff:10.0.0.1 is really 10.0.0.1
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _resolve(host: str, port: int, allow_private: bool) -> str:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise FetchError("This link's website could not be found") from None
    addresses = [info[4][0] for info in infos]
    if not addresses:
        raise FetchError("This link's website could not be found")
    if not allow_private and not all(_is_public(a) for a in addresses):
        raise FetchError("This link is not allowed")
    return addresses[0]


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, ip, **kwargs):
        super().__init__(host, **kwargs)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, ip, **kwargs):
        super().__init__(host, context=ssl.create_default_context(), **kwargs)
        self._ip = ip

    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        # Certificate and name are still verified against the ORIGINAL host name.
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def fetch_image_bytes(url: str, allow_private: bool = False) -> bytes:
    """Return the downloaded bytes (not yet validated as an image: use process_image)."""
    deadline = time.monotonic() + TOTAL_TIMEOUT

    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url.strip())
        if parts.scheme not in ("http", "https"):
            raise FetchError("Only http or https links are allowed")
        if parts.username or parts.password:
            raise FetchError("This link is not allowed")
        host = parts.hostname
        if not host:
            raise FetchError("This link is not valid")
        try:
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError:
            raise FetchError("This link is not valid") from None
        if not allow_private and port not in (80, 443):
            raise FetchError("This link is not allowed")

        ip = _resolve(host, port, allow_private)
        connection_class = (
            _PinnedHTTPSConnection if parts.scheme == "https" else _PinnedHTTPConnection
        )
        conn = connection_class(host, ip, port=port, timeout=CONNECT_TIMEOUT)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")

        try:
            conn.request(
                "GET",
                path,
                headers={"User-Agent": USER_AGENT, "Accept": "image/*,*/*;q=0.5"},
            )
            response = conn.getresponse()

            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise FetchError("This link could not be downloaded")
                url = urljoin(url, location)
                continue  # next hop is validated like the first

            if response.status != 200:
                raise FetchError(
                    "The website refused to send this image (try uploading the photo instead)"
                )

            content_type = (response.getheader("Content-Type") or "").lower()
            if not (content_type.startswith("image/") or content_type.startswith("application/octet-stream")):
                raise FetchError("This link is not a picture")
            declared = response.getheader("Content-Length")
            if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                raise FetchError("The photo is too large (10 MB maximum)")

            chunks, total = [], 0
            while True:
                if time.monotonic() > deadline:
                    raise FetchError("The download took too long")
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_BYTES:
                    raise FetchError("The photo is too large (10 MB maximum)")
                chunks.append(chunk)
            return b"".join(chunks)
        except FetchError:
            raise
        except (OSError, http.client.HTTPException, ssl.SSLError):
            raise FetchError("This link could not be downloaded") from None
        finally:
            conn.close()

    raise FetchError("Too many redirects")
