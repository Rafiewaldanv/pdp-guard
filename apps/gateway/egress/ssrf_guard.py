"""SSRF guard: allowlist hostname, IP publik, dan target terpin.

Resolusi DNS dilakukan sekali. Hasil tervalidasi dikembalikan sebagai
PinnedTarget dan klien upstream wajib koneksi langsung ke IP itu sambil
memvalidasi TLS SNI dan sertifikat terhadap hostname asli. Dengan begitu
DNS yang berubah setelah pre-check tidak dapat mengalihkan koneksi
(anti TOCTOU DNS rebinding).
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlparse

Resolver = Callable[[str], Awaitable[list[str]]]

DEFAULT_ALLOWLIST: frozenset[str] = frozenset(
    {
        "api.openai.com",
        "api.anthropic.com",
        "generativelanguage.googleapis.com",
        "aiplatform.googleapis.com",
    }
)


@dataclass(frozen=True, slots=True)
class PinnedTarget:
    scheme: str
    hostname: str
    port: int
    addresses: tuple[str, ...]
    base_path: str = ""

    @property
    def host_header(self) -> str:
        default = 443 if self.scheme == "https" else 80
        return self.hostname if self.port == default else f"{self.hostname}:{self.port}"


class SsrfBlocked(Exception):
    """Tujuan upstream ditolak. Pesan tidak memuat data user."""


async def default_resolver(hostname: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(hostname, 443, proto=socket.IPPROTO_TCP)
    return sorted({str(info[4][0]) for info in infos})


def _ip_is_public(ip_text: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


async def resolve_and_validate_upstream(
    url: str,
    allowlist: frozenset[str] | set[str],
    resolver: Resolver = default_resolver,
    allow_http: bool = False,
    allow_loopback_demo: bool = False,
) -> PinnedTarget:
    # allow_loopback_demo hanya untuk demo lokal dengan mock upstream di
    # mesin yang sama. Default mati, wajib mati di produksi, dan tetap
    # hanya mengizinkan loopback, bukan IP privat LAN atau metadata.
    """Validasi URL dan pin IP hasil resolusi sekali. Raise SsrfBlocked."""
    parsed = urlparse(url)
    if parsed.scheme != "https" and not (allow_http and parsed.scheme == "http"):
        raise SsrfBlocked("skema upstream harus https")
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise SsrfBlocked("hostname upstream kosong")
    if parsed.username or parsed.password:
        raise SsrfBlocked("kredensial di URL upstream dilarang")
    if hostname not in {host.lower() for host in allowlist}:
        raise SsrfBlocked("hostname upstream tidak ada di allowlist")
    # Hostname berupa IP literal tetap harus lolos cek IP publik.
    try:
        ipaddress.ip_address(hostname)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if is_ip_literal:
        if _ip_is_public(hostname) or (
            allow_loopback_demo and ipaddress.ip_address(hostname).is_loopback
        ):
            return PinnedTarget(parsed.scheme, hostname, port,
                                (hostname,), parsed.path.rstrip("/"))
        raise SsrfBlocked("IP upstream bukan IP publik")
    try:
        addresses = await resolver(hostname)
    except Exception as exc:
        raise SsrfBlocked("resolusi DNS upstream gagal") from exc
    if not addresses:
        raise SsrfBlocked("resolusi DNS upstream kosong")
    for address in addresses:
        if _ip_is_public(address):
            continue
        try:
            is_loopback = ipaddress.ip_address(address).is_loopback
        except ValueError:
            is_loopback = False
        if allow_loopback_demo and is_loopback:
            continue
        raise SsrfBlocked("DNS upstream mengarah ke IP non-publik")
    return PinnedTarget(parsed.scheme, hostname, port, tuple(addresses),
                        parsed.path.rstrip("/"))


async def validate_upstream_url(
    url: str,
    allowlist: frozenset[str] | set[str],
    resolver: Resolver = default_resolver,
    allow_http: bool = False,
    allow_loopback_demo: bool = False,
) -> str:
    """Kompatibilitas lama: validasi saja, kembalikan hostname."""
    target = await resolve_and_validate_upstream(
        url, allowlist, resolver, allow_http, allow_loopback_demo)
    return target.hostname
