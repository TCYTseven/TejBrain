"""HTTP clients for the TejBrain Edge Function (sync and async)."""

from __future__ import annotations

from typing import Any

import httpx

from tejbrain.config import Settings

JSON = dict[str, Any]


class TejBrainError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"TejBrain API error {status}: {message}")
        self.status = status
        self.message = message


def _drop_none(payload: JSON) -> JSON:
    return {k: v for k, v in payload.items() if v is not None}


def _unwrap(response: httpx.Response) -> Any:
    try:
        data = response.json()
    except ValueError:
        data = {"error": response.text}
    if response.is_error:
        raise TejBrainError(response.status_code, (data or {}).get("error", response.reason_phrase))
    return data


class _Requests:
    """Builds the (method, path, kwargs) for every endpoint, shared by both clients."""

    def __init__(self, settings: Settings):
        self.settings = settings

    def remember(self, content, dataset, metadata, chunk_size):
        body = {"content": content, "dataset": dataset or self.settings.dataset,
                "metadata": metadata, "chunk_size": chunk_size}
        return "POST", "/remember", {"json": _drop_none(body)}

    def recall(self, query, dataset, top_k, min_similarity):
        body = {"query": query, "dataset": dataset, "top_k": top_k,
                "min_similarity": min_similarity}
        return "POST", "/recall", {"json": _drop_none(body)}

    def forget(self, id, source_id, dataset):
        if not (id or source_id or dataset):
            raise ValueError("forget() needs id, source_id or dataset")
        return "POST", "/forget", {"json": _drop_none(
            {"id": id, "source_id": source_id, "dataset": dataset})}

    def memories(self, dataset, limit, offset):
        params = _drop_none({"dataset": dataset, "limit": limit, "offset": offset})
        return "GET", "/memories", {"params": params}

    def add_message(self, session_id, content, role, metadata):
        body = {"session_id": session_id, "content": content, "role": role, "metadata": metadata}
        return "POST", "/context/messages", {"json": _drop_none(body)}

    def messages(self, session_id, limit):
        return "GET", "/context/messages", {"params": {"session_id": session_id, "limit": limit}}

    def clear_session(self, session_id):
        return "DELETE", "/context/messages", {"params": {"session_id": session_id}}

    def context(self, query, session_id, dataset, top_k, history, min_similarity):
        body = {"query": query, "session_id": session_id, "dataset": dataset, "top_k": top_k,
                "history": history, "min_similarity": min_similarity}
        return "POST", "/context", {"json": _drop_none(body)}


def _headers(settings: Settings) -> dict[str, str]:
    return {"x-tejbrain-key": settings.api_key, "user-agent": "tejbrain-python/0.1"}


class TejBrain:
    """Synchronous client.

    >>> brain = TejBrain()                       # reads TEJBRAIN_URL / TEJBRAIN_API_KEY
    >>> brain.remember("I prefer pnpm over npm", dataset="prefs")
    >>> brain.recall("which package manager?")
    """

    def __init__(self, url: str | None = None, api_key: str | None = None, *,
                 settings: Settings | None = None, transport: httpx.BaseTransport | None = None):
        self.settings = settings or Settings.load(url, api_key)
        self._r = _Requests(self.settings)
        self._http = httpx.Client(base_url=self.settings.url, headers=_headers(self.settings),
                                  timeout=self.settings.timeout, transport=transport)

    def _call(self, spec) -> Any:
        method, path, kwargs = spec
        return _unwrap(self._http.request(method, path, **kwargs))

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> TejBrain:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def health(self) -> JSON:
        return _unwrap(self._http.get("/health"))

    # memory
    def remember(self, content: str, dataset: str | None = None, metadata: JSON | None = None,
                 chunk_size: int | None = None) -> JSON:
        return self._call(self._r.remember(content, dataset, metadata, chunk_size))

    def recall(self, query: str, dataset: str | None = None, top_k: int | None = None,
               min_similarity: float | None = None) -> list[JSON]:
        return self._call(self._r.recall(query, dataset, top_k, min_similarity))["results"]

    def forget(self, id: str | None = None, source_id: str | None = None,
               dataset: str | None = None) -> int:
        return self._call(self._r.forget(id, source_id, dataset))["deleted"]

    def memories(self, dataset: str | None = None, limit: int = 50, offset: int = 0) -> JSON:
        return self._call(self._r.memories(dataset, limit, offset))

    def datasets(self) -> list[JSON]:
        return self._call(("GET", "/datasets", {}))["datasets"]

    # context
    def add_message(self, session_id: str, content: str, role: str = "user",
                    metadata: JSON | None = None) -> JSON:
        return self._call(self._r.add_message(session_id, content, role, metadata))

    def messages(self, session_id: str, limit: int = 50) -> list[JSON]:
        return self._call(self._r.messages(session_id, limit))["messages"]

    def clear_session(self, session_id: str) -> int:
        return self._call(self._r.clear_session(session_id))["deleted"]

    def sessions(self) -> list[JSON]:
        return self._call(("GET", "/context/sessions", {}))["sessions"]

    def context(self, query: str, session_id: str | None = None, dataset: str | None = None,
                top_k: int | None = None, history: int | None = None,
                min_similarity: float | None = None) -> JSON:
        """Relevant memories + recent session messages, plus a ready-to-use ``prompt`` block."""
        return self._call(self._r.context(query, session_id, dataset, top_k, history,
                                          min_similarity))


class AsyncTejBrain:
    """Async twin of :class:`TejBrain` with the same methods."""

    def __init__(self, url: str | None = None, api_key: str | None = None, *,
                 settings: Settings | None = None,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings or Settings.load(url, api_key)
        self._r = _Requests(self.settings)
        self._http = httpx.AsyncClient(base_url=self.settings.url,
                                       headers=_headers(self.settings),
                                       timeout=self.settings.timeout, transport=transport)

    async def _call(self, spec) -> Any:
        method, path, kwargs = spec
        return _unwrap(await self._http.request(method, path, **kwargs))

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> AsyncTejBrain:
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def health(self) -> JSON:
        return _unwrap(await self._http.get("/health"))

    async def remember(self, content, dataset=None, metadata=None, chunk_size=None) -> JSON:
        return await self._call(self._r.remember(content, dataset, metadata, chunk_size))

    async def recall(self, query, dataset=None, top_k=None, min_similarity=None) -> list[JSON]:
        return (await self._call(self._r.recall(query, dataset, top_k, min_similarity)))["results"]

    async def forget(self, id=None, source_id=None, dataset=None) -> int:
        return (await self._call(self._r.forget(id, source_id, dataset)))["deleted"]

    async def memories(self, dataset=None, limit=50, offset=0) -> JSON:
        return await self._call(self._r.memories(dataset, limit, offset))

    async def datasets(self) -> list[JSON]:
        return (await self._call(("GET", "/datasets", {})))["datasets"]

    async def add_message(self, session_id, content, role="user", metadata=None) -> JSON:
        return await self._call(self._r.add_message(session_id, content, role, metadata))

    async def messages(self, session_id, limit=50) -> list[JSON]:
        return (await self._call(self._r.messages(session_id, limit)))["messages"]

    async def clear_session(self, session_id) -> int:
        return (await self._call(self._r.clear_session(session_id)))["deleted"]

    async def sessions(self) -> list[JSON]:
        return (await self._call(("GET", "/context/sessions", {})))["sessions"]

    async def context(self, query, session_id=None, dataset=None, top_k=None, history=None,
                      min_similarity=None) -> JSON:
        return await self._call(self._r.context(query, session_id, dataset, top_k, history,
                                                min_similarity))
