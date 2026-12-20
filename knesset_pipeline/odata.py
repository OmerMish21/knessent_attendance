"""Minimal client for the Knesset OData service (ParliamentInfo.svc).

Verified against $metadata on 2026-12-20:
- The service is OData v3 (EDMX 1.0, JSON "odata=minimalmetadata").
- JSON is returned with `Accept: application/json` (or `$format=json`).
- Server-side paging: 100 rows per page, next page in `odata.nextLink`
  (a relative URL with `$skiptoken`).
- `$count` works only with `Accept: text/plain`.
- `$filter` with `eq`, `and`, `or` works. Dates come back as naive ISO strings
  ("2026-11-10T00:00:00"), which are Israel local time.
"""

from __future__ import annotations

import logging
import time
from typing import Iterator
from urllib.parse import urljoin

import requests

log = logging.getLogger(__name__)

BASE_URL = "https://knesset.gov.il/Odata/ParliamentInfo.svc/"


class ODataClient:
    def __init__(
        self,
        base_url: str = BASE_URL,
        session: requests.Session | None = None,
        min_interval: float = 0.5,
        timeout: float = 60,
        retries: int = 4,
    ) -> None:
        self.base_url = base_url if base_url.endswith("/") else base_url + "/"
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", "knesset-attendance-dashboard/0.1")
        self.min_interval = min_interval  # politeness delay between requests
        self.timeout = timeout
        self.retries = retries
        self._last_request = 0.0

    def _get(self, url: str, params: dict | None = None, accept: str = "application/json") -> requests.Response:
        for attempt in range(self.retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()
            try:
                resp = self.session.get(url, params=params, headers={"Accept": accept}, timeout=self.timeout)
                if resp.status_code < 500 and resp.status_code != 429:
                    resp.raise_for_status()
                    return resp
                log.warning("HTTP %s for %s", resp.status_code, resp.url)
            except requests.ConnectionError as exc:
                log.warning("connection error for %s: %s", url, exc)
            if attempt == self.retries:
                break
            time.sleep(2 ** attempt)
        raise RuntimeError(f"giving up on {url} after {self.retries + 1} attempts")

    def iter_rows(self, entity: str, filter: str | None = None, select: list[str] | None = None) -> Iterator[dict]:
        """Yield every row of an entity set, following server-driven paging."""
        params: dict | None = {}
        if filter:
            params["$filter"] = filter
        if select:
            params["$select"] = ",".join(select)
        url = urljoin(self.base_url, entity)
        while url:
            data = self._get(url, params=params or None).json()
            yield from data.get("value", [])
            next_link = data.get("odata.nextLink")
            # nextLink already carries the filter and skiptoken
            url = urljoin(self.base_url, next_link) if next_link else None
            params = None

    def rows(self, entity: str, filter: str | None = None, select: list[str] | None = None) -> list[dict]:
        return list(self.iter_rows(entity, filter=filter, select=select))

    def rows_by_ids(self, entity: str, key: str, ids, chunk: int = 25) -> list[dict]:
        """Fetch rows whose `key` is in `ids`, in chunks of OR-ed filters."""
        ids = sorted(set(ids))
        out: list[dict] = []
        for i in range(0, len(ids), chunk):
            expr = " or ".join(f"{key} eq {int(x)}" for x in ids[i : i + chunk])
            out.extend(self.iter_rows(entity, filter=expr))
        return out

    def count(self, entity: str, filter: str | None = None) -> int:
        params = {"$filter": filter} if filter else None
        return int(self._get(urljoin(self.base_url, f"{entity}/$count"), params=params, accept="text/plain").text)
