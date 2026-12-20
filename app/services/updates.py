"""Updates aus dem Admin-Bereich.

Die App rollt nichts selbst aus. Sie schreibt einen Auftrag (``request.json``)
in den Austausch-Ordner; der Update-Dienst des Servers (``deploy/updater``)
prüft ihn noch einmal und ruft ``scripts/deploy.sh`` auf. Zurück kommen
``releases.json`` (mögliche Versionen) und ``status.json`` (Stand des Auftrags).

Aus dem Auftrag zählt beim Dienst allein der Name der Version. Die App kann
also keine Befehle auf den Server bringen, nur eine Version wünschen, die der
Dienst ohnehin anbieten würde.

Ohne Dienst bleibt der Ordner leer; die Seite sagt dann, wie man ihn einrichtet.
"""
from __future__ import annotations

import json
import os
import re
import uuid as uuid_lib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import version as version_info
from ..config import get_settings
from ..exceptions import AppError, Conflict
from ..models import AppUpdate, User
from . import audit

FORMAT = 1
RELEASES_FILE = "releases.json"
REQUEST_FILE = "request.json"
STATUS_FILE = "status.json"

TAG_RE = re.compile(r"^v\d+\.\d+\.\d+(?:-rc\d+)?$")

ACTIVE_STATUSES = ("queued", "running")
FINAL_STATUSES = ("succeeded", "failed", "rolled_back", "rejected")
HOST_STATES = {"running", *FINAL_STATUSES}

# Ein Auftrag ohne Rückmeldung gilt nach dieser Zeit als gescheitert (der
# Dienst bricht selbst nach 45 Minuten ab).
STALE_AFTER = timedelta(hours=2)
HISTORY_LIMIT = 20
NOTES_MAX = 20000
LOG_TAIL_MAX = 4000
JSON_MAX_BYTES = 2 * 1024 * 1024

MSG_UPDATER_MISSING = (
    "Auf diesem Server ist kein Update-Dienst eingerichtet. Updates laufen dann "
    "über die Kommandozeile (sh scripts/deploy.sh vX.Y.Z). Die Einrichtung steht "
    "in der Hilfe unter „Backup und Update“."
)
MSG_IN_PROGRESS = "Es läuft schon ein Update."
MSG_STALE = "Keine Rückmeldung vom Update-Dienst. Bitte auf dem Server nachsehen."


def now() -> datetime:
    return datetime.now(timezone.utc)


def queue_dir() -> Path:
    return Path(get_settings().update_queue_dir)


def valid_tag(tag: Any) -> bool:
    return isinstance(tag, str) and TAG_RE.fullmatch(tag) is not None


def _short(value: Any, limit: int) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:limit]


def _read_json(path: Path) -> dict | None:
    """Datei des Dienstes lesen; alles Unerwartete zählt als „nicht da“."""
    try:
        if path.stat().st_size > JSON_MAX_BYTES:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return None
    return data


@dataclass
class Releases:
    channel: str = "stable"
    pinned: str | None = None
    current: str | None = None
    generated_at: str | None = None
    items: list[dict] = field(default_factory=list)

    def get(self, tag: str) -> dict | None:
        return next((r for r in self.items if r["tag"] == tag), None)


def _release_item(raw: Any) -> dict | None:
    if not isinstance(raw, dict) or not valid_tag(raw.get("tag")):
        return None
    blocked = _short(raw.get("blocked_reason"), 80)
    return {
        "tag": raw["tag"],
        "version": raw["tag"][1:],
        "date": _short(raw.get("date"), 40),
        "prerelease": raw.get("prerelease") is True,
        "min_from": raw.get("min_from") if valid_tag(raw.get("min_from")) else None,
        "allowed": raw.get("allowed") is True,
        "blocked_reason": blocked,
        "blocked_message": blocked_message(blocked),
        "notes": (_short(raw.get("notes"), NOTES_MAX) or ""),
    }


def blocked_message(reason: str | None) -> str | None:
    if not reason:
        return None
    if reason == "pinned":
        return "Diese Instanz ist auf eine Version festgesetzt (PINNED_VERSION in der .env)."
    if reason.startswith("step_required:") and valid_tag(reason.split(":", 1)[1]):
        return f"Zwischenstopp nötig: erst {reason.split(':', 1)[1]}."
    return "Diese Version ist gesperrt."


def load_releases() -> Releases | None:
    """Liste des Dienstes; ``None`` = kein Dienst eingerichtet."""
    data = _read_json(queue_dir() / RELEASES_FILE)
    if data is None:
        return None
    raw_items = data.get("releases")
    items = [i for i in map(_release_item, raw_items if isinstance(raw_items, list) else []) if i]
    return Releases(
        channel="rc" if data.get("channel") == "rc" else "stable",
        pinned=data.get("pinned") if valid_tag(data.get("pinned")) else None,
        current=data.get("current") if valid_tag(data.get("current")) else None,
        generated_at=_short(data.get("generated_at"), 40),
        items=items,
    )


def read_status() -> dict | None:
    data = _read_json(queue_dir() / STATUS_FILE)
    if data is None or data.get("state") not in HOST_STATES:
        return None
    if not isinstance(data.get("request_id"), str) or not data["request_id"]:
        return None
    return data


def write_request(row: AppUpdate) -> None:
    """Auftrag hinterlegen: erst vollständig schreiben, dann umbenennen."""
    target = queue_dir() / REQUEST_FILE
    tmp = target.with_name(f"{REQUEST_FILE}.tmp.{os.getpid()}")
    body = {
        "format": FORMAT,
        "request_id": row.request_id,
        "target": row.target_version,
        "requested_at": now().isoformat(timespec="seconds"),
    }
    try:
        tmp.write_text(json.dumps(body), encoding="utf-8")
        os.chmod(tmp, 0o664)
        os.replace(tmp, target)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        raise AppError(
            409,
            "UPDATER_MISSING",
            "Der Auftrag ließ sich nicht hinterlegen (Austausch-Ordner nicht beschreibbar). "
            "Bitte den Update-Dienst neu einrichten.",
        ) from exc


def active_row(db: Session) -> AppUpdate | None:
    return db.execute(
        select(AppUpdate).where(
            AppUpdate.kind == "manual", AppUpdate.status.in_(ACTIVE_STATUSES)
        )
    ).scalar_one_or_none()


def check_target(rel: Releases, target: str) -> dict:
    """Die App prüft dasselbe wie der Dienst – für eine klare Meldung vor dem Code."""
    item = rel.get(target)
    if item is None:
        raise AppError(
            422,
            "UPDATE_TARGET_UNKNOWN",
            f"{target} steht für diese Instanz nicht zur Wahl (schon eingespielt, älter oder anderer Kanal).",
            field="target",
        )
    if not item["allowed"]:
        raise Conflict("UPDATE_TARGET_BLOCKED", item["blocked_message"] or "Diese Version ist gesperrt.", "target")
    return item


def create(db: Session, *, user: User, target: str, rel: Releases, request=None) -> AppUpdate:
    """Auftrag anlegen und dem Dienst hinterlegen (ohne Commit)."""
    if active_row(db) is not None:
        raise Conflict("UPDATE_IN_PROGRESS", MSG_IN_PROGRESS)
    uid = uuid_lib.uuid4()
    row = AppUpdate(
        uuid=uid,
        request_id=str(uid),
        kind="manual",
        target_version=target,
        from_version=rel.current or version_info.APP_VERSION,
        requested_by_user_id=user.id,
        status="queued",
    )
    db.add(row)
    db.flush()
    audit.write(
        db,
        action="update.requested",
        actor_user_id=user.id,
        target_type="app_update",
        target_id=row.id,
        payload={"from": row.from_version, "to": target},
        request=request,
    )
    write_request(row)
    return row


def _finish(db: Session, row: AppUpdate, state: str, message: str | None, backup: str | None) -> None:
    row.status = state
    row.host_message = message
    row.backup_path = backup
    row.finished_at = now()
    row.updated_at = now()
    audit.write(
        db,
        action=f"update.{state}",
        actor_user_id=None,
        target_type="app_update",
        target_id=row.id,
        payload={"from": row.from_version, "to": row.target_version, "kind": row.kind},
    )


def sync_status(db: Session) -> None:
    """``status.json`` in die Tabelle übertragen; hängende Aufträge schließen."""
    st = read_status()
    changed = False
    if st is not None:
        rid = st["request_id"][:100]
        row = db.execute(select(AppUpdate).where(AppUpdate.request_id == rid)).scalar_one_or_none()
        target = st.get("to")
        if row is None and rid.startswith("auto-") and valid_tag(target):
            row = AppUpdate(
                request_id=rid,
                kind="auto",
                target_version=target,
                from_version=st.get("from") if valid_tag(st.get("from")) else None,
                status="running",
            )
            db.add(row)
            db.flush()
            changed = True
        if row is not None and row.status in ACTIVE_STATUSES:
            message = _short(st.get("message"), 2000)
            if st["state"] == "running":
                if row.status != "running" or row.host_message != message:
                    row.status = "running"
                    row.host_message = message
                    row.updated_at = now()
                    changed = True
            else:
                _finish(db, row, st["state"], message, _short(st.get("backup"), 500))
                changed = True
    stale = db.execute(
        select(AppUpdate).where(
            AppUpdate.status.in_(ACTIVE_STATUSES), AppUpdate.updated_at < now() - STALE_AFTER
        )
    ).scalars().all()
    for row in stale:
        _finish(db, row, "failed", MSG_STALE, None)
        changed = True
    if changed:
        db.commit()


def find(db: Session, value: str) -> AppUpdate | None:
    try:
        uid = uuid_lib.UUID(value)
    except ValueError:
        return None
    return db.execute(select(AppUpdate).where(AppUpdate.uuid == uid)).scalar_one_or_none()


def _user_name(db: Session, user_id: int | None) -> str | None:
    if user_id is None:
        return None
    user = db.get(User, user_id)
    return f"{user.first_name} {user.last_name}".strip() if user else None


def row_out(db: Session, row: AppUpdate, *, with_log: bool = False) -> dict:
    out = {
        "uuid": str(row.uuid),
        "kind": row.kind,
        "target": row.target_version,
        "from_version": row.from_version,
        "status": row.status,
        "message": row.host_message,
        "backup": row.backup_path,
        "requested_by": _user_name(db, row.requested_by_user_id),
        "requested_at": row.requested_at,
        "finished_at": row.finished_at,
        "log_tail": None,
    }
    if with_log:
        st = read_status()
        if st is not None and st["request_id"] == row.request_id:
            out["log_tail"] = _short(st.get("log_tail"), LOG_TAIL_MAX)
    return out


def overview(db: Session, *, mfa_ready: bool) -> dict:
    rel = load_releases()
    rows = db.execute(
        select(AppUpdate).order_by(AppUpdate.requested_at.desc(), AppUpdate.id.desc()).limit(HISTORY_LIMIT)
    ).scalars().all()
    active = active_row(db)
    return {
        "version": version_info.APP_VERSION,
        "commit": version_info.git_commit(),
        "updater_installed": rel is not None,
        "updater_hint": None if rel is not None else MSG_UPDATER_MISSING,
        "channel": rel.channel if rel else None,
        "pinned": rel.pinned if rel else None,
        "checked_at": rel.generated_at if rel else None,
        "mfa_ready": mfa_ready,
        "releases": rel.items if rel else [],
        "active": row_out(db, active) if active else None,
        "history": [row_out(db, r) for r in rows],
    }
