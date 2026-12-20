#!/usr/bin/env sh
# Gibt den Namen des Rechners aus, auf dem der aktuelle Docker-Kontext läuft:
# bei einem entfernten Kontext (ssh://user@host) den Host, sonst localhost.
# dev/e2e.sh und dev/doku-screenshots.sh erreichen darüber den Wegwerf-Stapel.
endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null || true)}
case "$endpoint" in
    ssh://*) host=${endpoint#ssh://}; host=${host##*@}; host=${host%%[:/]*} ;;
    tcp://*) host=${endpoint#tcp://}; host=${host%%[:/]*} ;;
    *) host=localhost ;;
esac
echo "$host"
