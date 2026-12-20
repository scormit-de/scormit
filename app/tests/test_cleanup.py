"""Cleanup-Service: alte Soft-Deletes werden tatsächlich entfernt."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone


def _create_and_delete(client, db, title, days_ago):
    """Kurs anlegen und als vor ``days_ago`` Tagen gelöscht markieren; gibt die ID zurück."""
    import uuid

    from app.models import Course

    r = client.post("/api/v1/courses", json={"title": title})
    assert r.status_code == 201, r.text
    cid = uuid.UUID(r.json()["data"]["course"]["id"])
    course = db.get(Course, cid)
    course.deleted_at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    db.commit()
    return cid


def test_cleanup_removes_old_soft_deletes(client, completed_setup, db):
    from app.models import Course
    from app.services.cleanup import run_cleanup

    old = _create_and_delete(client, db, "Alt", 100)
    recent = _create_and_delete(client, db, "Neu", 1)

    counts = run_cleanup()
    assert counts["courses"] == 1, counts
    db.expire_all()
    assert db.get(Course, old) is None
    assert db.get(Course, recent) is not None


def test_cleanup_respects_ttl_setting(client, completed_setup, db):
    from app.models import Course
    from app.services import settings as settings_repo
    from app.services.cleanup import run_cleanup

    cid = _create_and_delete(client, db, "Zwei Tage", 2)
    settings_repo.set_value(db, "cleanup_soft_delete_days", 1)
    db.commit()

    counts = run_cleanup()
    assert counts["courses"] == 1, counts
    db.expire_all()
    assert db.get(Course, cid) is None


def test_cleanup_clears_expired_sessions(client, completed_setup, db):
    from app.models import User, UserSession
    from app.services.cleanup import run_cleanup

    token_value = "abandoned-test-token-1234567890"
    sess = UserSession(
        token=token_value,
        user_id=db.query(User).first().id,
        expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    db.add(sess)
    db.commit()
    counts = run_cleanup()
    assert counts["expired_sessions"] >= 1
    db.expire_all()
    assert db.query(UserSession).filter(UserSession.token == token_value).first() is None
