"""Self-Service-Endpunkte für den eingeloggten User.

Diese Routen sind bewusst von der Regel „Admin-Aktionen nur mit Cookie“ ausgenommen:

- ``GET /api/v1/me`` ist der kanonische Identitäts-Probe-Endpoint —
  ein Bearer-Token muss seinen Owner abfragen können (z. B. zur
  Verifikation, dass der Token funktioniert). Bei Bearer-Auth nennt die
  Antwort zusätzlich den Token und seine wirksamen Scopes (``data.token``).
- ``PUT /api/v1/me`` ist Profil-Edit (Self-Service); ``cookie_only`` ist
  hier Pflicht — Namensänderungen sollen nicht von M2M-Tokens initiiert
  werden können, sonst kann ein gestohlener Token den Display-Namen
  manipulieren.
- ``POST /api/v1/me/theme`` ist UI-Präferenz; ``cookie_only`` analog.
- ``/api/v1/me/terms*`` — Anzeige + Accept + Reject der Nutzungsbedingungen.
  Reject invalidiert die Session und löscht das Session-Cookie.
- ``POST /api/v1/me/iserv/unlink`` — eigene IServ-Verknüpfung lösen
  (HTMLShare ADR 0003); ``cookie_only``, weil es eine Anmelde-Einstellung ist.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import CurrentUser, _effective_scopes, cookie_only, get_current_user
from ..exceptions import AppError, Conflict, ValidationError
from ..models import ApiToken, UserSession
from ..schemas import Envelope, envelope
from ..schemas.api_token import CallerTokenOut
from ..schemas.legal import TermsAcceptIn, TermsForUserOut, TermsRejectIn
from ..schemas.user import MeOut, ProfileUpdate, UserOut
from ..schemas.signup import CredentialsIn
from ..services import audit, iserv as iserv_service, legal
from ..services import signup as signup_service

router = APIRouter(prefix="/api/v1/me", tags=["me"])


@router.get("", response_model=Envelope[MeOut])
def me(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    """Identitäts-Probe — beide Auth-Methoden erlaubt (siehe Modul-Docstring).

    Bei Bearer-Auth kommt ``token`` dazu: ``scopes`` sind die wirksamen
    Rechte (dieselbe Rechnung wie ``require_scope``), ``granted_scopes``
    die am Token gespeicherte Liste. Bei Cookie-Session ist ``token`` null.
    """
    out = MeOut.model_validate(user.user)
    if user.auth_method == "bearer":
        row = db.get(ApiToken, user.token_id)
        if row is not None:
            out.token = CallerTokenOut(
                id=row.id,
                name=row.name,
                prefix=row.prefix,
                scopes=sorted(_effective_scopes(db, user)),
                granted_scopes=list(row.scopes or []),
                expires_at=row.expires_at,
            )
    return envelope(out)


@router.put("", response_model=Envelope[UserOut])
def update_profile(
    payload: ProfileUpdate,
    request: Request,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """Self-Service-Update der eigenen Stammdaten (Vor-/Nachname).

    Email bleibt Admin-Recht (ADR 0002).
    """
    first_name = payload.first_name.strip()
    last_name = payload.last_name.strip()
    changes: dict = {}
    if first_name != user.user.first_name:
        changes["first_name"] = {"old": user.user.first_name, "new": first_name}
        user.user.first_name = first_name
    if last_name != user.user.last_name:
        changes["last_name"] = {"old": user.user.last_name, "new": last_name}
        user.user.last_name = last_name
    if changes:
        user.user.updated_at = datetime.now(timezone.utc)
        audit.write(
            db,
            action="user.profile_updated",
            actor_user_id=user.user.id,
            target_type="user",
            target_id=user.user.id,
            payload={"self_service": True, "changes": list(changes.keys())},
            request=request,
        )
    db.commit()
    db.refresh(user.user)
    return envelope(UserOut.model_validate(user.user))


@router.post("/theme", status_code=204)
def set_theme(
    pref: Annotated[str, Form()],
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """Theme-Präferenz persistieren. Cookie-only."""
    if pref not in ("light", "dark"):
        return Response(status_code=204)  # silently ignore bogus values
    user.user.theme_pref = pref
    db.commit()
    return Response(status_code=204)


# --- Zugangsdaten nachtragen (ADR 0006) ----------------------------------

@router.post("/credentials", response_model=Envelope[UserOut])
def set_credentials(
    payload: CredentialsIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """E-Mail + Passwort für ein selbst registriertes Konto ohne Zugangsdaten.

    Danach ist es ein normales Konto (Login per E-Mail/Passwort). Wer schon
    Zugangsdaten hat, ändert sein Passwort über ``/auth/password-change``.
    """
    if not user.user.is_credentialless:
        raise Conflict(
            "CREDENTIALS_PRESENT",
            "Für dieses Konto sind schon Zugangsdaten hinterlegt.",
        )
    signup_service.set_credentials(
        db, user.user, payload.email, payload.password, payload.password_repeat
    )
    user.user.updated_at = datetime.now(timezone.utc)
    audit.write(
        db,
        action="user.credentials.set",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        request=request,
    )
    db.commit()
    db.refresh(user.user)
    return envelope(UserOut.model_validate(user.user))


# --- IServ-Verknüpfung ------------------------------------------------------

@router.post("/iserv/unlink", status_code=204)
def unlink_iserv(
    request: Request,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """Eigene IServ-Verknüpfung lösen (HTMLShare ADR 0003).

    Wer per Selbstanlage entstanden ist, hat kein Passwort — für den wäre die
    Verknüpfung der einzige Zugang. Statt ihn auszusperren, erklärt die
    Antwort den Weg: erst ein Passwort setzen lassen, dann lösen.
    """
    if not user.user.is_iserv_linked:
        return Response(status_code=204)
    if not iserv_service.can_unlink(user.user):
        raise Conflict(
            "ISERV_UNLINK_LOCKOUT",
            "Für dieses Konto ist kein Passwort hinterlegt — ohne die "
            "IServ-Verknüpfung gäbe es keinen Weg mehr hinein. Bitte zuerst "
            "über die Administration ein Passwort setzen lassen.",
        )
    iserv_service.unlink(user.user)
    audit.write(
        db,
        action="user.iserv.unlinked",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        payload={"by_admin": False},
        request=request,
    )
    db.commit()
    return Response(status_code=204)


# --- Nutzungsbedingungen ----------------------------------------------------

@router.get("/terms", response_model=Envelope[TermsForUserOut])
def get_terms_for_user(
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """Aktueller Text + ob der User noch zustimmen muss.

    Wird vom Modal beim Reload abgefragt, falls die Frontend-State-Variablen
    veraltet sein könnten (z. B. nach Versionswechsel während der Sitzung).
    """
    state = legal.get_current_terms(db)
    db.commit()  # Lazy-Seed-Persistenz
    return envelope(
        TermsForUserOut(
            text=state.text,
            version=state.version,
            needs_acceptance=legal.needs_acceptance(user.user, state),
        )
    )


@router.post("/accept-terms", status_code=204)
def accept_terms(
    payload: TermsAcceptIn,
    request: Request,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """User-seitige Bestätigung der aktuellen Fassung.

    Race-Schutz: die ``version`` im Payload muss der serverseitig aktuellen
    Version entsprechen — sonst hat der User eine veraltete Fassung
    bestätigt und wir antworten 409 STALE_TERMS_VERSION. Frontend laedt
    daraufhin das Modal neu.
    """
    state = legal.get_current_terms(db)
    if payload.version != state.version:
        db.commit()
        raise Conflict(
            "STALE_TERMS_VERSION",
            "Die Nutzungsbedingungen wurden zwischenzeitlich aktualisiert. "
            "Bitte die Seite neu laden und erneut zustimmen.",
        )
    user.user.terms_accepted_at = datetime.now(timezone.utc)
    user.user.terms_accepted_version = state.version
    audit.write(
        db,
        action="terms.accepted",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        payload={"version": state.version},
        request=request,
    )
    db.commit()
    return Response(status_code=204)


@router.post("/reject-terms", status_code=204)
def reject_terms(
    payload: TermsRejectIn,
    request: Request,
    response: Response,
    user: Annotated[CurrentUser, Depends(cookie_only)],
    db: Annotated[Session, Depends(get_db)],
):
    """Reject = Session sofort invalidieren und Cookie löschen.

    Kein Versionsprüfen — selbst wenn der User eine veraltete Fassung
    ablehnt, ist die Ablehnung gültig. Audit-Log hält die Version fest,
    die der User gesehen hat (laut Payload).
    """
    audit.write(
        db,
        action="terms.rejected",
        actor_user_id=user.id,
        target_type="user",
        target_id=user.id,
        payload={"version": payload.version},
        request=request,
    )
    token = request.cookies.get("session")
    if token:
        db.execute(
            UserSession.__table__.delete().where(UserSession.token == token)
        )
    db.commit()
    response.delete_cookie("session", path="/")
    return Response(status_code=204)
