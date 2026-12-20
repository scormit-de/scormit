"""Konto-Sicherung einspielen (Stufe 9c): Probelauf und Übernahme.

Schutz wie HTML-Share ``packages._plan_import``: Alles wird geprüft, bevor
etwas geschrieben wird.

- Pfade: kein ``..``, kein absoluter Pfad, kein ``\\``, keine Laufwerksbuchstaben,
  keine Symlinks, keine Dateien außerhalb des Manifests, keine fehlenden Dateien.
- Größe und SHA-256 jeder Datei wie im Manifest; Grenzen für Dateizahl,
  entpackte Größe und Packrate (ZIP-Bombe).
- ``backup_format_version`` höher als bekannt → Ablehnung mit klarer Meldung.
- Jeder Kurs (Arbeitsstand und Versionen) wird gegen ``schema/`` geprüft.

Beim Übernehmen bekommt jeder Kurs eine neue UUID und die importierende Person
als ``owner``; nichts wird überschrieben. Medien werden wie ein Upload neu geprüft
(Bilder neu kodiert, SVG neu bereinigt, Video/Audio mit ffprobe); ändert sich
dabei der Hash, werden die Verweise umgeschrieben. H5P-Inhalte bekommen neue
``contentId``s (ADR 0002); fehlende Bibliotheken werden gemeldet, nicht installiert.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import stat
import tempfile
import uuid
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..exceptions import AppError
from ..models import Course, CourseMember, CourseVersion, User, UserBackup
from . import audit, av, course_schema, h5p_client, media
from . import h5p as h5p_service
from .backups import ACCOUNT, BACKUP_FORMAT_VERSION, FORMAT, MANIFEST, owned_courses

MAX_FILES = 20_000
MAX_MANIFEST = 4 * 1024 * 1024
MAX_RATIO = 200
_DRIVE = re.compile(r"^[A-Za-z]:")
_COURSE_FILE = re.compile(r"^content/[0-9a-f-]{36}/(course|versions/\d{1,6})\.json$")
_MEDIA_FILE = re.compile(r"^media/[0-9a-f]{64}\.[a-z0-9]{2,5}$")
_H5P_FILE = re.compile(r"^h5p/[A-Za-z0-9_-]{1,64}\.h5p$")


def _bad(message: str, code: str = "BACKUP_INVALID") -> AppError:
    return AppError(422, code, message)


def _safe_name(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or _DRIVE.match(name) or "\x00" in name:
        return False
    parts = PurePosixPath(name).parts
    return all(p not in ("", ".", "..") for p in parts)


def _read_json(zf: zipfile.ZipFile, name: str, limit: int):
    info = zf.getinfo(name)
    if info.file_size > limit:
        raise _bad(f"{name} ist zu groß.")
    try:
        return json.loads(zf.read(name).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise _bad(f"{name} ist kein gültiges JSON.") from exc


def plan(db: Session, user: User, path: Path, max_bytes: int) -> dict:
    """Probelauf: prüft alles und beschreibt, was angelegt würde. Schreibt nichts."""
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise _bad("Das ist keine gültige ZIP-Datei.") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES:
            raise _bad("Die Sicherung enthält zu viele Dateien.")
        names = set()
        total = 0
        for info in infos:
            if info.is_dir():
                continue
            if not _safe_name(info.filename):
                raise _bad(f"Unerlaubter Dateipfad in der Sicherung: {info.filename[:100]}")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise _bad("Die Sicherung enthält einen symbolischen Link.")
            if info.filename in names:
                raise _bad("Eine Datei kommt in der Sicherung doppelt vor.")
            if info.compress_size and info.file_size > 1024 * 1024 and info.file_size / info.compress_size > MAX_RATIO:
                raise _bad("Die Sicherung ist verdächtig stark gepackt (ZIP-Bombe?).")
            total += info.file_size
            names.add(info.filename)
        if total > max_bytes:
            raise AppError(413, "BACKUP_TOO_LARGE", f"Die Sicherung ist entpackt größer als {max_bytes // 1024 // 1024} MB.")
        if MANIFEST not in names:
            raise _bad("Das ist keine Scormit-Sicherung (manifest.json fehlt).")
        manifest = _read_json(zf, MANIFEST, MAX_MANIFEST)
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise _bad("Das ist keine Scormit-Sicherung.")
        version = manifest.get("backup_format_version")
        if not isinstance(version, int) or version < 1:
            raise _bad("Die Sicherung hat keine gültige Formatversion.")
        if version > BACKUP_FORMAT_VERSION:
            raise AppError(422, "BACKUP_VERSION_UNSUPPORTED",
                           f"Diese Sicherung stammt aus einer neueren Scormit-Version ({manifest.get('app_version', '?')}). "
                           "Diese Instanz kann sie noch nicht lesen. Bitte nach dem nächsten Update erneut versuchen.")
        listed = {}
        for entry in manifest.get("files") or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                raise _bad("Das Manifest ist beschädigt.")
            p = entry["path"]
            if not (p in (ACCOUNT, "README.html") or _COURSE_FILE.match(p) or _MEDIA_FILE.match(p) or _H5P_FILE.match(p)):
                raise _bad(f"Unbekannte Datei im Manifest: {p[:100]}")
            listed[p] = entry
        extra = names - set(listed) - {MANIFEST}
        if extra:
            raise _bad(f"Datei ohne Eintrag im Manifest: {sorted(extra)[0][:100]}")
        missing = set(listed) - names
        if missing:
            raise _bad(f"Datei fehlt in der Sicherung: {sorted(missing)[0][:100]}")
        for p, entry in listed.items():
            info = zf.getinfo(p)
            if info.file_size != entry.get("size"):
                raise _bad(f"Größe stimmt nicht: {p[:100]}")
            h = hashlib.sha256()
            with zf.open(info) as fh:
                while chunk := fh.read(1024 * 1024):
                    h.update(chunk)
            if h.hexdigest() != entry.get("sha256"):
                raise _bad(f"Prüfsumme stimmt nicht: {p[:100]} (Datei beschädigt oder verändert).")

        account = _read_json(zf, ACCOUNT, MAX_MANIFEST)
        courses = account.get("courses") if isinstance(account, dict) else None
        if not isinstance(courses, list) or not courses:
            raise _bad("Die Sicherung enthält keine Kurse.")
        existing = {c.title for c in owned_courses(db, user.id)}
        out_courses = []
        h5p_items = []
        media_count = sum(1 for p in listed if p.startswith("media/"))
        for c in courses:
            path_ = c.get("path") if isinstance(c, dict) else None
            if path_ not in listed or not _COURSE_FILE.match(path_ or ""):
                raise _bad("Ein Kurs verweist auf eine fehlende Datei.")
            docs = [_read_json(zf, path_, 50 * 1024 * 1024)]
            numbers = [v.get("number") for v in c.get("versions") or []]
            if len(numbers) != len(set(numbers)):
                raise _bad("Eine Versionsnummer kommt doppelt vor.")
            for v in c.get("versions") or []:
                if v.get("file") not in listed:
                    raise _bad("Eine Version verweist auf eine fehlende Datei.")
                if not isinstance(v.get("number"), int):
                    raise _bad("Eine Version hat keine Nummer.")
                docs.append(_read_json(zf, v["file"], 50 * 1024 * 1024))
            for doc in docs:
                if not isinstance(doc, dict) or doc.get("schemaVersion") != course_schema.SCHEMA_VERSION:
                    raise _bad(f"Kurs „{c.get('title', '?')}“ hat ein unbekanntes Format.")
                problems = course_schema.validate_course(doc)
                if problems:
                    raise _bad(f"Kurs „{c.get('title', '?')}“ ist ungültig: {problems[0].path} {problems[0].message}"[:500])
            for p in (c.get("media") or {}).values():
                if p not in listed:
                    raise _bad("Ein Medium fehlt in der Sicherung.")
            for item in c.get("h5p") or []:
                if item.get("file") not in listed:
                    raise _bad("Ein H5P-Inhalt fehlt in der Sicherung.")
                library = item.get("library") or ""
                h5p_items.append({
                    "course": docs[0]["title"], "library": library,
                    "allowed": bool(library) and h5p_service.library_allowed(db, library),
                })
            title = docs[0]["title"]
            out_courses.append({
                "title": title, "newTitle": _new_title(title, existing), "versions": len(docs) - 1,
                "lessons": len(docs[0]["lessons"]),
            })
            existing.add(_new_title(title, existing))
        warnings = []
        if h5p_items and not h5p_service.available(db):
            warnings.append("H5P ist auf dieser Instanz nicht eingerichtet; H5P-Blöcke bleiben leer.")
        blocked = sorted({i["library"] for i in h5p_items if not i["allowed"]})
        if blocked:
            warnings.append("Nicht freigegebene H5P-Typen werden nicht übernommen: " + ", ".join(blocked))
        if manifest.get("app_version") and manifest.get("alembic_revision") and manifest.get("app_version") != _app_version():
            warnings.append(f"Die Sicherung stammt aus Scormit {manifest['app_version']}; diese Instanz läuft mit {_app_version()}.")
        return {
            "source": {"instance": manifest.get("instance") or "", "appVersion": manifest.get("app_version") or "",
                       "createdAt": manifest.get("created_at") or "", "user": manifest.get("user_display_name") or ""},
            "courses": out_courses,
            "mediaCount": media_count,
            "h5pCount": len(h5p_items),
            "warnings": warnings,
        }


def _app_version() -> str:
    from ..version import APP_VERSION
    return APP_VERSION


def _new_title(title: str, existing: set[str]) -> str:
    if title not in existing:
        return title
    for n in range(1, 100):
        candidate = f"{title} (importiert{'' if n == 1 else f' {n}'})"[:200]
        if candidate not in existing:
            return candidate
    return f"{title[:180]} ({uuid.uuid4().hex[:6]})"


def _rewrite(value, refs: dict[str, str], h5p_ids: dict[str, str]):
    """Medien-Verweise und H5P-Kennungen ersetzen (tiefe Kopie)."""
    if isinstance(value, str):
        m = media.REF.match(value)
        if m and m.group(1) in refs:
            return f"sha256:{refs[m.group(1)]}"
        return value
    if isinstance(value, list):
        return [_rewrite(v, refs, h5p_ids) for v in value]
    if isinstance(value, dict):
        out = {k: _rewrite(v, refs, h5p_ids) for k, v in value.items()}
        if isinstance(out.get("contentId"), str) and out["contentId"] in h5p_ids:
            out["contentId"] = h5p_ids[out["contentId"]]
        return out
    return value


def _import_media(db: Session, user: User, name: str, data: bytes) -> str | None:
    """Ein Medium wie einen Upload prüfen und ablegen; neuer Hash oder ``None``."""
    ext = name.rsplit(".", 1)[-1]
    try:
        if ext == "vtt":
            asset, _ = media.store(db, media.Processed(av.sanitize_vtt(data), av.VTT_MIME, None, None), user.id)
            return asset.sha256
        if ext in ("png", "jpg", "webp", "gif", "svg"):
            asset, _ = media.store(db, media.process(data), user.id)
            return asset.sha256
        work = media.media_dir() / "work"
        work.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=work, suffix=".import", delete=False) as fh:
            fh.write(data)
            raw = Path(fh.name)
        out = raw.with_suffix(".out")
        try:
            info = av.probe(raw)
            if not info.playable:
                return None
            mime = av.remux(raw, info, out)
            asset, _ = media.store_file(db, out, mime, user.id, width=info.width, height=info.height,
                                        duration_ms=info.duration_ms)
            return asset.sha256
        finally:
            raw.unlink(missing_ok=True)
            out.unlink(missing_ok=True)
    except (media.MediaRejected, av.AVRejected):
        return None


def apply(db: Session, user: User, row: UserBackup, path: Path, max_bytes: int) -> dict:
    """Sicherung übernehmen. Prüft vorher noch einmal alles (``plan``)."""
    preview = plan(db, user, path, max_bytes)
    existing = {c.title for c in owned_courses(db, user.id)}
    skipped_media = 0
    h5p_failed: list[str] = []
    created: list[dict] = []
    with zipfile.ZipFile(path) as zf:
        account = json.loads(zf.read(ACCOUNT).decode("utf-8"))
        refs: dict[str, str] = {}
        for c in account["courses"]:
            for old_sha, name in sorted((c.get("media") or {}).items()):
                if old_sha in refs:
                    continue
                new_sha = _import_media(db, user, name, zf.read(name))
                if new_sha is None:
                    skipped_media += 1
                else:
                    refs[old_sha] = new_sha
        for c in account["courses"]:
            draft = json.loads(zf.read(c["path"]).decode("utf-8"))
            new_id = uuid.uuid4()
            title = _new_title(draft["title"], existing)
            existing.add(title)
            course = Course(id=new_id, title=title, draft={}, revision=1, created_by=user.id)
            db.add(course)
            db.flush()
            db.add(CourseMember(course_id=new_id, user_id=user.id, role="owner", added_by=user.id))
            h5p_ids: dict[str, str] = {}
            for item in c.get("h5p") or []:
                library = item.get("library") or ""
                if not h5p_service.available(db) or not h5p_service.library_allowed(db, library):
                    h5p_failed.append(library or item["contentId"])
                    continue
                try:
                    result = h5p_client.import_package(zf.read(item["file"]), h5p_client.Caller(user.id, user.display_name, user.role))
                except (h5p_client.H5PUnavailable, h5p_client.H5PError) as exc:
                    h5p_failed.append(f"{library} ({exc})"[:200])
                    continue
                if not h5p_service.library_allowed(db, result["library"]):
                    h5p_failed.append(result["library"])
                    continue
                h5p_service.register(db, result["contentId"], new_id, result["library"], user.id)
                h5p_ids[item["contentId"]] = result["contentId"]

            def fix(doc: dict) -> dict:
                out = _rewrite(copy.deepcopy(doc), refs, h5p_ids)
                out["id"] = str(new_id)
                out["title"] = title if doc is draft else out["title"]
                return out

            new_draft = fix(draft)
            new_draft["revision"] = max(1, int(new_draft.get("revision", 1)))
            course.draft, course.revision = new_draft, new_draft["revision"]
            all_refs = media.refs_in(new_draft)
            for v in sorted(c.get("versions") or [], key=lambda x: x["number"]):
                snap = fix(json.loads(zf.read(v["file"]).decode("utf-8")))
                note = (v.get("note") or "").strip() or None
                try:
                    created_at = datetime.fromisoformat(v["createdAt"])
                except (KeyError, TypeError, ValueError):
                    created_at = None
                version = CourseVersion(course_id=new_id, number=v["number"], snapshot=snap, note=note,
                                        source="restore", created_by=user.id)
                if created_at is not None:
                    version.created_at = created_at
                db.add(version)
                all_refs |= media.refs_in(snap)
            problems = course_schema.validate_course(new_draft)
            if problems:  # pragma: no cover - plan() hat es schon geprüft
                raise _bad(f"Kurs „{title}“ ist nach dem Umschreiben ungültig.")
            known = set(db.execute(select(media.MediaAsset.sha256).where(media.MediaAsset.sha256.in_(all_refs))).scalars())
            media.link(db, new_id, known)
            created.append({"id": str(new_id), "title": title})
    row.status = "applied"
    result = {"created": created, "skippedMedia": skipped_media, "h5pFailed": h5p_failed}
    row.preview = {**preview, "result": result}
    audit.write(db, action="backup.imported", actor_user_id=user.id, target_type="backup",
                payload={"courses": len(created), "skipped_media": skipped_media, "h5p_failed": len(h5p_failed)})
    db.commit()
    return result
