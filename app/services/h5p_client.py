"""Aufrufe der App an den H5P-Dienst (``/internal/…``, Stufe 5, ADR 0002).

Der Browser erreicht nur ``/h5p/…`` über den Proxy; diese Funktionen sprechen
die internen Wege an, die der Proxy nie durchreicht. Kennwort und Nutzer kommen
in die Köpfe wie beim Proxy; ``role`` entscheidet im Dienst über das
Installieren von Bibliotheken (nur ``superadmin``).
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from ..config import get_settings

TIMEOUT = httpx.Timeout(120.0, connect=5.0)


class H5PUnavailable(RuntimeError):
    """Dienst nicht erreichbar oder nicht eingerichtet."""


class H5PError(RuntimeError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass(frozen=True)
class Caller:
    user_id: int
    name: str = "Scormit"
    role: str = "teacher"


SYSTEM = Caller(0, "Scormit", "teacher")


def configured() -> bool:
    return bool(get_settings().h5p_service_token)


def _headers(caller: Caller) -> dict[str, str]:
    return {
        "x-h5p-service-token": get_settings().h5p_service_token,
        "x-user-id": str(caller.user_id),
        "x-user-name": caller.name,
        "x-user-role": caller.role,
    }


def _request(method: str, path: str, caller: Caller, **kwargs) -> httpx.Response:
    if not configured():
        raise H5PUnavailable("H5P_SERVICE_TOKEN fehlt.")
    try:
        with httpx.Client(base_url=get_settings().h5p_service_url, timeout=TIMEOUT) as client:
            headers = {**_headers(caller), **kwargs.pop("headers", {})}
            res = client.request(method, path, headers=headers, **kwargs)
    except httpx.HTTPError as exc:
        raise H5PUnavailable(str(exc)) from exc
    if res.status_code >= 400:
        try:
            err = res.json()["error"]
            raise H5PError(res.status_code, err.get("code", "H5P_ERROR"), err.get("message", ""))
        except (ValueError, KeyError, TypeError):
            raise H5PError(res.status_code, "H5P_ERROR", res.text[:300]) from None
    return res


def content_types(caller: Caller) -> dict:
    return _request("GET", "/internal/content-types", caller).json()


def install(machine_name: str, caller: Caller) -> dict:
    return _request("POST", f"/internal/content-types/{machine_name}/install", caller).json()


def import_package(data: bytes, caller: Caller) -> dict:
    return _request("POST", "/internal/import", caller, content=data,
                    headers={"content-type": "application/octet-stream"}).json()


def create_content(library: str, params: dict, title: str | None, caller: Caller) -> dict:
    return _request("POST", "/internal/contents", caller, json={"library": library, "params": params, "title": title}).json()


def get_content(content_id: str, caller: Caller = SYSTEM) -> dict:
    return _request("GET", f"/internal/contents/{content_id}", caller).json()


def copy_content(content_id: str, caller: Caller) -> str:
    return _request("POST", f"/internal/contents/{content_id}/copy", caller).json()["contentId"]


def export_package(content_id: str, caller: Caller = SYSTEM) -> bytes:
    return _request("GET", f"/internal/contents/{content_id}/export", caller).content


def delete_content(content_id: str, caller: Caller = SYSTEM) -> None:
    _request("DELETE", f"/internal/contents/{content_id}", caller)


def list_contents(caller: Caller = SYSTEM) -> list[dict]:
    return _request("GET", "/internal/contents", caller).json()["contents"]


def standalone_file(path: str, caller: Caller = SYSTEM) -> tuple[bytes, str]:
    """``content/<id>/…`` oder ``libraries/<ordner>/…`` für h5p-standalone (Vorschau)."""
    res = _request("GET", f"/internal/standalone/{path}", caller)
    return res.content, res.headers.get("content-type", "application/octet-stream")


def semantics(library: str, caller: Caller = SYSTEM) -> list:
    """``semantics.json`` einer installierten Bibliothek (``"H5P.MultiChoice 1.16"``)."""
    from urllib.parse import quote
    return _request("GET", f"/internal/semantics/{quote(library)}", caller).json()
