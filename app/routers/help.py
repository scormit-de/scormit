"""Rollenbezogene Hilfe (``docs/hilfe``), übernommen aus HTML-Share (docs/herkunft.md).

- ``/hilfe/themen`` Übersicht der eigenen Bereiche, ``/hilfe/themen/<bereich>/<seite>``
- ``/hilfe/zu?pfad=…`` „Hilfe zu dieser Seite“ → passende Seite oder Übersicht
- ``/hilfe/neu`` Neuigkeiten, ``/hilfe/bilder/…`` (nur mit Anmeldung)

Lehrkräfte sehen nur ihren Bereich, Admins und Superadmins zusätzlich die
Administration. Erklärvideos gibt es in Scormit (noch) nicht.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, get_optional_user
from ..services import help as help_svc
from .web import _ctx, templates

router = APIRouter(include_in_schema=False)

_NOT_FOUND = HTTPException(
    status_code=404,
    detail={"error": {"code": "NOT_FOUND", "message": "Diese Hilfeseite gibt es nicht."}},
)


def _area_or_404(user: CurrentUser, area: str) -> None:
    # Fremde Bereiche antworten wie unbekannte: 404, kein Hinweis auf Admin-Seiten.
    if area not in help_svc.areas_for(user.user):
        raise _NOT_FOUND


@router.get("/hilfe", include_in_schema=False)
def help_root():
    return RedirectResponse(url="/hilfe/themen", status_code=303)


@router.get("/hilfe/themen", response_class=HTMLResponse)
def help_index(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    areas = help_svc.areas_for(user.user)
    return templates.TemplateResponse(
        "hilfe/themen.html",
        {
            **_ctx(request, db, user.user),
            "user": user.user,
            "sections": [
                {"area": a, "name": help_svc.AREAS[a], "pages": help_svc.pages_in(a)}
                for a in areas
            ],
        },
    )


@router.get("/hilfe/zu")
def help_for_route(
    pfad: str = "",
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    page = help_svc.page_for_route(pfad, help_svc.areas_for(user.user))
    return RedirectResponse(url=page.url if page else "/hilfe/themen", status_code=303)


@router.get("/hilfe/neu", response_class=HTMLResponse)
def help_news(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        "hilfe/neu.html",
        {
            **_ctx(request, db, user.user),
            "user": user.user,
            "news": help_svc.news_for(help_svc.areas_for(user.user)),
        },
    )


@router.get("/hilfe/themen/{area}/{slug}", response_class=HTMLResponse)
def help_page(
    area: str,
    slug: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    if user is None:
        return RedirectResponse(url="/", status_code=303)
    _area_or_404(user, area)
    page = help_svc.get_page(area, slug)
    if page is None or slug == "index":
        raise _NOT_FOUND
    return templates.TemplateResponse(
        "hilfe/seite.html",
        {
            **_ctx(request, db, user.user),
            "user": user.user,
            "page": page,
            "area_name": help_svc.AREAS[area],
            "siblings": help_svc.pages_in(area),
        },
    )


@router.get("/hilfe/bilder/{area}/{name}")
def help_image(
    area: str,
    name: str,
    user: Annotated[CurrentUser | None, Depends(get_optional_user)] = None,
):
    if user is None:
        raise _NOT_FOUND
    _area_or_404(user, area)
    found = help_svc.media_path("bilder", area, name)
    if found is None:
        raise _NOT_FOUND
    path, media_type = found
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})
