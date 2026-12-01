"""MCP tool adapter: every tool of every configured MCP server becomes a registry tool named `<alias>.<tool>`.

`KEELCHAT_MCP_SERVERS` lists servers as `alias=target` pairs separated by commas. A target starting with `http`
is a streamable-HTTP endpoint (`https://`, or `http://` on loopback only: a plaintext external server would carry
headers and arguments in the clear, so it is refused and skipped); anything else is a command line started over stdio. `KEELCHAT_MCP_HEADERS_<ALIAS>`
(alias upper-cased, anything not a letter or digit as `_`) holds `Name: value` pairs separated by commas that an HTTP
server gets on every request, typically `Authorization: Bearer <key>`; values are secrets and are never logged. Servers are contacted at discovery
(startup and build); a server that cannot be reached is logged and skipped so the platform still starts. Calls run
through the Tool Gateway like any other tool: allow list, timeout, retries, breaker, scrub, untrusted output.

Each call opens its own session. For an HTTP server that is one request; for a stdio server it starts the command
every call, so production deployments should prefer HTTP servers.
"""

from __future__ import annotations

import asyncio
import os
import re
import shlex
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

from keelchat.capabilities.tools import ToolError
from keelchat.logging import get_logger
from keelchat.registry.core import Registry, ToolFn, ToolSpec, model_from_json_schema

log = get_logger("mcp")

ENV = "KEELCHAT_MCP_SERVERS"
HEADERS_ENV = "KEELCHAT_MCP_HEADERS_"


def servers_from_env() -> dict[str, str]:
    out: dict[str, str] = {}
    for item in filter(None, (s.strip() for s in os.getenv(ENV, "").split(","))):
        alias, sep, target = item.partition("=")
        if not sep or not alias.strip() or not target.strip():
            raise ValueError(f"{ENV}: expected alias=target, got {item!r}")
        out[alias.strip()] = target.strip()
    return out


LOOPBACK = {"localhost", "127.0.0.1", "::1", "[::1]"}


def check_target(alias: str, target: str) -> None:
    """An HTTP server is reached over TLS unless it is on this machine."""
    if target.startswith("http://") and (urlsplit(target).hostname or "") not in LOOPBACK:
        raise ValueError(f"{ENV}: {alias!r} is a plaintext http:// server that is not on loopback; use https://")


def headers_env_name(alias: str) -> str:
    return HEADERS_ENV + re.sub(r"[^A-Z0-9]", "_", alias.upper())


def headers_from_env(servers: dict[str, str]) -> dict[str, dict[str, str]]:
    """Per-alias request headers for the HTTP servers among `servers`. Headers set for a stdio server are ignored with a
    warning; a pair that isn't `Name: value` is a configuration error."""
    out: dict[str, dict[str, str]] = {}
    for alias, target in servers.items():
        name = headers_env_name(alias)
        raw = os.getenv(name, "")
        if not raw.strip():
            continue
        if not target.startswith("http"):
            log.warning("mcp headers ignored: not an http server", server=alias, variable=name)
            continue
        headers: dict[str, str] = {}
        for item in filter(None, (s.strip() for s in raw.split(","))):
            header, sep, value = item.partition(":")
            if not sep or not header.strip() or not value.strip():
                raise ValueError(f"{name}: expected 'Name: value', got a pair without a colon")  # the value may be a secret
            headers[header.strip()] = value.strip()
        out[alias] = headers
    return out


def _http_client(headers: dict[str, str] | None) -> Any:
    """The client an HTTP server is reached through (the library the MCP transports take), with the transport's own
    timeouts: a server may hold a stream open."""
    import httpx2

    return httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30.0, read=300.0))


@asynccontextmanager
async def session(target: str, headers: dict[str, str] | None = None) -> AsyncIterator[Any]:
    from mcp import ClientSession

    if target.startswith("http"):
        from mcp.client.streamable_http import streamable_http_client

        async with (
            _http_client(headers) as http,
            streamable_http_client(target, http_client=http) as streams,
            ClientSession(streams[0], streams[1]) as s,
        ):
            await s.initialize()
            yield s
    else:
        from mcp.client.stdio import StdioServerParameters, stdio_client

        command, *args = shlex.split(target)
        async with stdio_client(StdioServerParameters(command=command, args=args)) as (read, write), ClientSession(read, write) as s:
            await s.initialize()
            yield s


def _result_data(result: Any) -> Any:
    if getattr(result, "structured_content", None) is not None:
        return result.structured_content
    texts = [c.text for c in result.content if getattr(c, "type", "") == "text"]
    return texts[0] if len(texts) == 1 else texts


def _tool_fn(name: str, target: str, remote: str, headers: dict[str, str] | None) -> ToolFn:
    async def call(**args: Any) -> Any:
        try:
            async with session(target, headers) as s:
                result = await s.call_tool(remote, args)
        except Exception as e:  # transport, protocol or process failure: structured for the gateway
            raise ToolError(name, "upstream", e.__class__.__name__) from e
        if getattr(result, "is_error", False):
            raise ToolError(name, "upstream", "server returned an error")
        return _result_data(result)

    return call


async def _listed(target: str, headers: dict[str, str] | None) -> Any:
    async with session(target, headers) as s:
        return await s.list_tools()


async def list_tools(alias: str, target: str, *, headers: dict[str, str] | None = None, timeout_s: float) -> list[ToolSpec]:
    listed = await asyncio.wait_for(_listed(target, headers), timeout=timeout_s)  # a server that never answers is cut off
    specs = []
    for t in listed.tools:
        name = f"{alias}.{t.name}"
        hints = t.annotations
        # MCP's own default is "may have side effects" unless the server says readOnlyHint; a destructive hint is a
        # write whatever else it says. Writes get no retries and are never offered to the planner. The hint is the
        # server's word, not proof: a tenant who needs a stronger guarantee lists the tool nowhere.
        writes = hints is None or not hints.read_only_hint or bool(hints.destructive_hint)
        specs.append(
            ToolSpec(
                name=name,
                fn=_tool_fn(name, target, t.name, headers),
                input_model=model_from_json_schema(name, t.input_schema or {}),
                output_schema=t.output_schema or {},
                timeout_s=timeout_s,
                retries=0 if writes else 1,
                side_effects="write" if writes else "none",
                description=t.description or t.title or "",
                origin="mcp",
            )
        )
    return specs


async def _list_all(servers: dict[str, str], headers: dict[str, dict[str, str]], timeout_s: float) -> list[list[ToolSpec] | BaseException]:
    return await asyncio.gather(*(list_tools(a, t, headers=headers.get(a), timeout_s=timeout_s) for a, t in servers.items()), return_exceptions=True)


def register_mcp_servers(
    registry: Registry, servers: dict[str, str] | None = None, *, headers: dict[str, dict[str, str]] | None = None, timeout_s: float = 10.0
) -> list[str]:
    """Sync entry point for discovery (which may run inside an event loop): all servers are listed concurrently on one
    loop in a worker thread, bounded by `timeout_s`. Runs once, at startup (Runtime and the CLI call discover()).
    `headers` defaults to what KEELCHAT_MCP_HEADERS_<ALIAS> sets per server."""
    try:
        servers = servers_from_env() if servers is None else servers
        headers = headers_from_env(servers) if headers is None else headers
    except ValueError as e:  # bad configuration is logged; the platform still starts with its own tools
        log.error("mcp configuration invalid", error=str(e))
        return []
    servers = dict(servers)  # filtered here, never the caller's mapping
    for alias, target in list(servers.items()):
        try:
            check_target(alias, target)
        except ValueError as e:  # one refused server must not take the others down
            log.error("mcp server refused", server=alias, error=str(e))
            del servers[alias]
    if not servers:
        return []
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        results = pool.submit(asyncio.run, _list_all(servers, headers, timeout_s)).result(timeout=timeout_s + 5)
    except Exception as e:
        log.error("mcp servers unavailable", servers=sorted(servers), error=f"{e.__class__.__name__}: {e}")
        return []
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    registered: list[str] = []
    for alias, result in zip(servers, results, strict=True):
        if isinstance(result, BaseException):  # a server that is down must not take the platform down
            log.error("mcp server unavailable", server=alias, error=f"{result.__class__.__name__}: {result}")
            continue
        for spec in result:
            registry.add_tool(spec)
            registered.append(spec.name)
        log.info("mcp tools registered", server=alias, tools=[s.name for s in result], headers=sorted(headers.get(alias, {})))  # names only
    return registered
