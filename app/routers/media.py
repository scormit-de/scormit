"""Medien (`/api/v1/media`, Stufe 2.3).

Hochladen prüft den Typ per Inhalt, entfernt Metadaten und bereinigt SVG
(``services/media``). Laden nur, wenn ich das Medium selbst hochgeladen habe
oder es in einem meiner Kurse steckt. Ausgeliefert wird immer mit
``nosniff`` und einer CSP, die nichts ausführt; SVG zusätzlich in der Sandbox.
"""
from __future__ import annotations

import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, require_scope
from ..exceptions import AppError, NotFound
from ..models import MediaAsset, MediaJob
from ..schemas import envelope
from ..services import audit, av, media, svg_sanitize
from ..services import settings as settings_service

router = APIRouter(prefix="/api/v1/media", tags=["media"])
_SHA = re.compile(r"^[0-9a-f]{64}$")
CHUNK = 1024 * 1024


def _asset_dict(asset: MediaAsset) -> dict:
    return {"ref": f"sha256:{asset.sha256}", "mime": asset.mime, "bytes": asset.bytes,
            "width": asset.width, "height": asset.height}


def _av_dict(asset: MediaAsset) -> dict:
    return {**_asset_dict(asset), "durationMs": asset.duration_ms}


def _limits(db: Session) -> dict:
    return {
        "imageMaxMb": int(settings_service.get_scalar(db, "media_max_mb", 10) or 10),
        "avMaxMb": int(settings_service.get_scalar(db, "media_av_max_mb", 100) or 100),
        "av": av.available(),
        "convert": av.available() and bool(settings_service.get_scalar(db, "media_convert_enabled", True)),
    }


@router.get("/limits")
def media_limits(
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Grenzen für den Editor: Bildgröße, Video/Audio-Größe, ob Umwandeln geht."""
    return envelope(_limits(db))


def _is_image(head: bytes) -> bool:
    return (head.startswith((b"\x89PNG", b"\xff\xd8\xff", b"GIF87a", b"GIF89a"))
            or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
            or svg_sanitize.looks_like_svg(head))


@router.post("", status_code=201)
async def upload_media(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_scope("media:write"))],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File()],
    convert: Annotated[bool, Form()] = False,
):
    """Hochladen: Bild (PNG, JPEG, WebP, GIF, SVG bereinigt), Video (MP4, WebM, MOV),
    Audio (MP3, M4A, OGG) oder Untertitel (WebVTT). ``convert`` (nur Video/Audio):
    im Hintergrund in eine kleinere, überall abspielbare Datei umwandeln."""
    limits = _limits(db)
    head = await file.read(4096)
    if not head:
        raise AppError(415, "MEDIA_TYPE", "Die Datei ist leer.")

    if av.looks_like_vtt(head) or _is_image(head):
        is_vtt = av.looks_like_vtt(head)
        max_mb = 2 if is_vtt else limits["imageMaxMb"]
        limit = max_mb * 1024 * 1024
        raw = bytearray(head)
        while chunk := await file.read(CHUNK):
            raw += chunk
            if len(raw) > limit:
                raise AppError(413, "MEDIA_TOO_LARGE", f"Die Datei ist größer als {max_mb} MB.")
        try:
            if is_vtt:
                processed = media.Processed(av.sanitize_vtt(bytes(raw)), av.VTT_MIME, None, None)
            else:
                processed = media.process(bytes(raw))
        except (media.MediaRejected, av.AVRejected) as exc:
            raise AppError(exc.status, exc.code, exc.message, "file") from None
        asset, created = media.store(db, processed, user.id)
        if created:
            audit.write(db, action="media.uploaded", actor_user_id=user.id, target_type="media",
                        payload={"sha256": asset.sha256, "mime": asset.mime, "bytes": asset.bytes}, request=request)
        db.commit()
        return envelope(_asset_dict(asset))

    # Video/Audio: auf die Platte streamen, prüfen, Metadaten entfernen.
    if not limits["av"]:
        raise AppError(415, "MEDIA_TYPE", "Erlaubt sind PNG, JPEG, WebP, GIF und SVG.", "file")
    if convert and not limits["convert"]:
        raise AppError(422, "MEDIA_CONVERT_DISABLED", "Umwandeln ist auf diesem Server abgeschaltet.", "convert")
    max_mb = limits["avMaxMb"]
    limit = max_mb * 1024 * 1024
    work = media.media_dir() / "work"
    work.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=work, suffix=".upload")
    raw_path = Path(name)
    out_path = raw_path.with_suffix(".out")
    try:
        size = len(head)
        with os.fdopen(fd, "wb") as fh:
            fh.write(head)
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise AppError(413, "MEDIA_TOO_LARGE", f"Die Datei ist größer als {max_mb} MB.")
                fh.write(chunk)
        try:
            info = await run_in_threadpool(av.probe, raw_path)
            if not info.playable and not convert:
                raise av.AVRejected(415, "MEDIA_NOT_PLAYABLE",
                                    "Dieses Format spielen nicht alle Browser ab. Wähle „Umwandeln“.")
            if info.playable:
                mime = await run_in_threadpool(av.remux, raw_path, info, out_path)
                keep = out_path
            else:
                # Wird ohnehin umgewandelt; bis dahin spielt es nicht überall.
                mime = "video/mp4" if info.kind == "video" else "audio/mp4"
                keep = raw_path
        except av.AVRejected as exc:
            raise AppError(exc.status, exc.code, exc.message, "file") from None
        asset, created = media.store_file(db, keep, mime, user.id, width=info.width, height=info.height,
                                          duration_ms=info.duration_ms)
        job = None
        if convert and not asset.replaced_by:
            job = MediaJob(source_sha=asset.sha256, user_id=user.id, status="queued")
            db.add(job)
            db.flush()
        if created:
            audit.write(db, action="media.uploaded", actor_user_id=user.id, target_type="media",
                        payload={"sha256": asset.sha256, "mime": asset.mime, "bytes": asset.bytes,
                                 "convert": bool(job)}, request=request)
        db.commit()
        out = _av_dict(asset)
        out.update({"kind": info.kind, "playable": info.playable, "estimatedBytes": info.estimate()})
        if job is not None:
            out["job"] = {"id": str(job.id), "status": job.status, "progress": 0}
        return envelope(out)
    finally:
        raw_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


@router.get("/jobs/{job_id}")
def media_job(
    job_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(require_scope("media:write"))],
    db: Annotated[Session, Depends(get_db)],
):
    """Stand des Umwandelns (nur für die Person, die hochgeladen hat)."""
    job = db.get(MediaJob, job_id)
    if job is None or job.user_id != user.id:
        raise NotFound("media_job", "Diesen Auftrag gibt es nicht.")
    out = {"id": str(job.id), "status": job.status, "progress": job.progress, "error": job.error,
           "ref": f"sha256:{job.source_sha}"}
    if job.status == "done" and job.result_sha:
        result = db.get(MediaAsset, job.result_sha)
        if result is not None:
            out["result"] = _av_dict(result)
    return envelope(out)


@router.get("/{sha256}")
def get_media(
    sha256: Annotated[str, PathParam(pattern=r"^[0-9a-f]{64}$")],
    user: Annotated[CurrentUser, Depends(require_scope("courses:read"))],
    db: Annotated[Session, Depends(get_db)],
):
    asset = media.resolve(db, sha256)
    path = media.path_for(asset.sha256) if asset is not None else None
    if asset is None or not media.accessible(db, user.id, sha256) or not path.is_file():
        raise NotFound("media", "Dieses Medium gibt es nicht, oder du hast keinen Zugriff.")
    csp = "default-src 'none'; img-src 'self' data:; media-src 'self'; style-src 'unsafe-inline'"
    if asset.mime == media.SVG_MIME:
        csp += "; sandbox"
    return FileResponse(
        path,
        media_type=asset.mime,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": csp,
            "Cache-Control": "private, max-age=31536000, immutable",
            "Content-Disposition": "inline",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )
