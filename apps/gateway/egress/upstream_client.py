"""Klien upstream dengan pinning IP tervalidasi (anti DNS rebinding).

Jalur produksi memakai HTTP/1.1 langsung ke IP hasil resolusi sekali dari
SSRF guard, dengan TLS SNI dan verifikasi sertifikat terhadap hostname
asli serta header Host hostname asli. Redirect tidak pernah diikuti.
Body response dibaca terbatas (anti OOM), Accept-Encoding dikendalikan
ke identity, dan content-encoding lain hanya diterima bila dapat
didekode aman di bawah batas ukuran, selain itu gagal tertutup.

Transport httpx yang disuntikkan eksplisit (tes) tetap didukung lewat
helper yang sama dengan batas ukuran dan penolakan redirect yang sama.
"""

from __future__ import annotations

import asyncio
import gzip
import ssl
import zlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

from apps.gateway.egress.ssrf_guard import PinnedTarget

DEFAULT_MAX_RESPONSE_BYTES = 8 * 1024 * 1024


class UpstreamError(Exception):
    """Upstream gagal. Body upstream tidak pernah diteruskan mentah."""


@dataclass(frozen=True)
class UpstreamTimeouts:
    connect: float = 10.0
    read: float = 60.0
    write: float = 10.0
    pool: float = 5.0


def build_upstream_client(
    transport: httpx.AsyncBaseTransport | None = None,
    timeout_seconds: float = 60.0,
    timeouts: UpstreamTimeouts | None = None,
) -> httpx.AsyncClient:
    t = timeouts or UpstreamTimeouts(read=timeout_seconds)
    return httpx.AsyncClient(
        transport=transport,
        timeout=httpx.Timeout(t.read, connect=t.connect, write=t.write,
                              pool=t.pool),
        follow_redirects=False,
        trust_env=False,
        headers={"accept-encoding": "identity"},
    )


def decode_body(raw: bytes, content_encoding: str, max_bytes: int) -> bytes:
    """Dekode body di bawah batas. Encoding rusak atau asing gagal."""
    encoding = (content_encoding or "identity").strip().lower()
    if encoding in ("", "identity"):
        if len(raw) > max_bytes:
            raise UpstreamError("response upstream melebihi batas ukuran")
        return raw
    try:
        if encoding == "gzip":
            decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
        elif encoding == "deflate":
            decompressor = zlib.decompressobj()
        else:
            raise UpstreamError("content-encoding upstream tidak didukung")
        decoded = decompressor.decompress(raw, max_bytes + 1)
        if len(decoded) > max_bytes or decompressor.unconsumed_tail:
            raise UpstreamError("response upstream melebihi batas ukuran")
        decoded += decompressor.flush(max_bytes + 1 - len(decoded))
    except UpstreamError:
        raise
    except (zlib.error, gzip.BadGzipFile, OSError) as exc:
        raise UpstreamError("body upstream terkompresi rusak") from exc
    if len(decoded) > max_bytes:
        raise UpstreamError("response upstream melebihi batas ukuran")
    return decoded


@dataclass
class UpstreamResponse:
    status_code: int
    headers: dict[str, str]
    body: bytes


class _PinnedConnection:
    """Satu koneksi HTTP/1.1 ke IP terpin, TLS SNI hostname asli."""

    def __init__(self, target: PinnedTarget, timeouts: UpstreamTimeouts,
                 max_bytes: int) -> None:
        self.target = target
        self.timeouts = timeouts
        self.max_bytes = max_bytes
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.status_code = 0
        self.headers: dict[str, str] = {}

    async def open(self, method: str, path: str, headers: dict[str, str],
                   body: bytes) -> None:
        target = self.target
        ssl_context: ssl.SSLContext | None = None
        server_hostname: str | None = None
        if target.scheme == "https":
            ssl_context = ssl.create_default_context()
            ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
            server_hostname = target.hostname
        last_error: Exception | None = None
        for address in target.addresses:
            try:
                if ssl_context is not None:
                    connection = asyncio.open_connection(
                        address, target.port, ssl=ssl_context,
                        server_hostname=server_hostname,
                        ssl_handshake_timeout=self.timeouts.connect)
                else:
                    connection = asyncio.open_connection(
                        address, target.port)
                self.reader, self.writer = await asyncio.wait_for(
                    connection, timeout=self.timeouts.connect)
                break
            except (OSError, TimeoutError, ssl.SSLError) as exc:
                last_error = exc
                self.reader = self.writer = None
        if self.reader is None or self.writer is None:
            raise UpstreamError("koneksi upstream gagal") from last_error
        full_path = (target.base_path + path) or "/"
        lines = [f"{method} {full_path} HTTP/1.1",
                 f"Host: {target.host_header}",
                 "Accept-Encoding: identity",
                 "Connection: close",
                 f"Content-Length: {len(body)}"]
        for name, value in headers.items():
            if name.lower() in ("host", "accept-encoding", "connection",
                                "content-length"):
                continue
            lines.append(f"{name}: {value}")
        head = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")
        try:
            self.writer.write(head + body)
            await asyncio.wait_for(self.writer.drain(),
                                   timeout=self.timeouts.write)
            await self._read_head()
        except UpstreamError:
            raise
        except (OSError, TimeoutError) as exc:
            raise UpstreamError("tulis upstream gagal") from exc

    async def _readline(self) -> bytes:
        if self.reader is None:
            raise UpstreamError('koneksi upstream belum terbuka')
        try:
            return await asyncio.wait_for(self.reader.readline(),
                                          timeout=self.timeouts.read)
        except TimeoutError as exc:
            raise UpstreamError("baca upstream timeout") from exc

    async def _read_head(self) -> None:
        status_line = await self._readline()
        parts = status_line.decode("iso-8859-1").strip().split(" ", 2)
        if len(parts) < 2 or not parts[0].startswith("HTTP/"):
            raise UpstreamError("status upstream tidak valid")
        try:
            self.status_code = int(parts[1])
        except ValueError as exc:
            raise UpstreamError("status upstream tidak valid") from exc
        headers: dict[str, str] = {}
        while True:
            line = await self._readline()
            if line in (b"\r\n", b"\n", b""):
                break
            name, _, value = line.decode("iso-8859-1").partition(":")
            headers[name.strip().lower()] = value.strip()
            if len(headers) > 200:
                raise UpstreamError("header upstream terlalu banyak")
        self.headers = headers

    async def _read_exact(self, count: int) -> bytes:
        if self.reader is None:
            raise UpstreamError('koneksi upstream belum terbuka')
        try:
            return await asyncio.wait_for(self.reader.readexactly(count),
                                          timeout=self.timeouts.read)
        except (TimeoutError, asyncio.IncompleteReadError) as exc:
            raise UpstreamError("body upstream terpotong") from exc

    async def iter_body(self) -> AsyncIterator[bytes]:
        """Yield body mentah (belum didekode) dengan batas total keras."""
        if self.reader is None:
            raise UpstreamError('koneksi upstream belum terbuka')
        total = 0
        encoding = self.headers.get("transfer-encoding", "").lower()
        if "chunked" in encoding:
            while True:
                size_line = (await self._readline()).strip()
                try:
                    size = int(size_line.split(b";")[0], 16)
                except ValueError as exc:
                    raise UpstreamError("chunk upstream tidak valid") from exc
                if size == 0:
                    while True:
                        trailer = await self._readline()
                        if trailer in (b"\r\n", b"\n", b""):
                            break
                    return
                total += size
                if total > self.max_bytes:
                    raise UpstreamError(
                        "response upstream melebihi batas ukuran")
                chunk = await self._read_exact(size)
                await self._read_exact(2)
                yield chunk
        elif "content-length" in self.headers:
            try:
                length = int(self.headers["content-length"])
            except ValueError as exc:
                raise UpstreamError("content-length upstream tidak valid") from exc
            if length > self.max_bytes:
                raise UpstreamError("response upstream melebihi batas ukuran")
            remaining = length
            while remaining > 0:
                chunk = await self._read_exact(min(65536, remaining))
                remaining -= len(chunk)
                yield chunk
        else:
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        self.reader.read(65536), timeout=self.timeouts.read)
                except TimeoutError as exc:
                    raise UpstreamError("baca upstream timeout") from exc
                if not chunk:
                    return
                total += len(chunk)
                if total > self.max_bytes:
                    raise UpstreamError(
                        "response upstream melebihi batas ukuran")
                yield chunk

    async def close(self) -> None:
        if self.writer is not None:
            self.writer.close()
            try:
                await self.writer.wait_closed()
            except OSError:
                pass
            self.writer = None


@asynccontextmanager
async def pinned_stream(
    target: PinnedTarget, method: str, path: str,
    headers: dict[str, str], body: bytes,
    timeouts: UpstreamTimeouts, max_bytes: int,
) -> AsyncIterator[tuple[int, dict[str, str], AsyncIterator[bytes]]]:
    conn = _PinnedConnection(target, timeouts, max_bytes)
    try:
        await conn.open(method, path, headers, body)
        yield conn.status_code, conn.headers, conn.iter_body()
    finally:
        await conn.close()


async def pinned_request(
    target: PinnedTarget, method: str, path: str,
    headers: dict[str, str], body: bytes,
    timeouts: UpstreamTimeouts, max_bytes: int,
) -> UpstreamResponse:
    async with pinned_stream(target, method, path, headers, body,
                             timeouts, max_bytes) as (status, hdrs, chunks):
        raw = b"".join([chunk async for chunk in chunks])
    decoded = decode_body(raw, hdrs.get("content-encoding", ""), max_bytes)
    return UpstreamResponse(status, hdrs, decoded)
