import asyncio
import random
from collections.abc import Awaitable, Iterable
from typing import TypedDict, Unpack

import httpx

from backend.models import Raw

RETRY_STATUS = {429, 500, 502, 503, 504}

FETCH_ERRORS = (httpx.HTTPError, KeyError, TypeError, ValueError)


class RequestOptions(TypedDict, total=False):
    params: dict[str, str | int]
    headers: dict[str, str]
    json: Raw
    timeout: float


async def request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    retries: int = 4,
    **options: Unpack[RequestOptions],
) -> httpx.Response:
    """Request that backs off and retries on 429/5xx, then raises on any error."""
    for attempt in range(1, retries + 2):
        r = await client.request(method, url, **options)
        if r.status_code in RETRY_STATUS and attempt <= retries:
            wait = r.headers.get("Retry-After", "")
            delay = int(wait) if wait.isdigit() else 2**attempt
            await asyncio.sleep(delay + random.random() * 2)
            continue
        r.raise_for_status()
        return r
    raise AssertionError("unreachable")


async def get(
    client: httpx.AsyncClient,
    url: str,
    *,
    retries: int = 4,
    **options: Unpack[RequestOptions],
) -> httpx.Response:
    return await request(client, "GET", url, retries=retries, **options)


async def post(
    client: httpx.AsyncClient,
    url: str,
    *,
    retries: int = 4,
    **options: Unpack[RequestOptions],
) -> httpx.Response:
    return await request(client, "POST", url, retries=retries, **options)


async def gather_lists[T](calls: Iterable[Awaitable[list[T]]]) -> list[T]:
    """Run the awaitables together and join the lists they return, in order."""
    return [item for page in await asyncio.gather(*calls) for item in page]
