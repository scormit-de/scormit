"""Zentrale Settings-Klasse — liest .env genau einmal beim Import.

Übernommen aus HTML-Share (docs/herkunft.md), um Kurs-, Medien- und
H5P-Werte ergänzt.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Statische Konfiguration aus .env.

    Dynamische Werte (SMTP, Branding, IServ, Schalter) liegen in der Tabelle
    ``app_settings`` und sind zur Laufzeit per Admin-UI und API änderbar.
    """

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    # Branding (Defaults; Wizard kann sie überschreiben und in app_settings persistieren)
    app_name: str = "Scormit"
    app_theme_color: str = "#0d6efd"
    app_language: Literal["de"] = "de"

    # Persistenz
    database_url: str = "postgresql+psycopg://scormit:scormit@db:5432/scormit"

    # Sicherheit
    app_secret: str = Field(..., min_length=16)
    encryption_key: str = Field(..., min_length=32)  # 32-Byte hex == 64 Zeichen
    trusted_proxies: str = "127.0.0.1"
    # Nur für Stapel ohne Proxy (Tests, lokale Entwicklung): vollständige Adresse
    # mit Schema und Port, z. B. ``http://testhost:18081``. Leer = ``https://<share_host>``.
    public_base_url: str = Field(default="", pattern=r"^(https?://[^/\s]+)?$")

    # Dateigrenzen stehen in ``app_settings`` (Admin → Einstellungen), nicht hier.
    data_dir: str = "/app/data"  # media/, exports/, git-mirror/

    # H5P-Dienst (ADR 0002): nur im internen Netz, Kennwort zwischen App und Dienst.
    # Ohne Token bleibt der H5P-Block aus.
    h5p_service_url: str = "http://h5p:8080"
    h5p_service_token: str = ""

    # Updates aus dem Admin-Bereich: Austausch-Ordner mit dem Update-Dienst des
    # Servers (deploy/updater). Die App schreibt nur ``request.json`` hinein.
    update_queue_dir: str = "/app/update-queue"

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Einmaliger Settings-Bezug; FastAPI cached den Aufruf."""
    return Settings()  # type: ignore[call-arg]
