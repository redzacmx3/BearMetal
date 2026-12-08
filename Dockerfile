# BearMetal als Container: Python (nur Standardbibliothek) plus Docker-CLI mit Compose-Plugin.
# BearMetal steuert über den Docker-Socket des Hosts den llama-Container (Backend-Wechsel) und startet die Sandbox.
# Betrieb und Volumes: deploy/compose.yml und docs/BETRIEB.md.
FROM docker:28-cli AS docker

FROM python:3.12-slim
COPY --from=docker /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose

LABEL org.opencontainers.image.title="BearMetal" \
      org.opencontainers.image.description="Benchmarks für llama.cpp (Router-Modus) auf AMD-GPUs, Vulkan gegen ROCm" \
      org.opencontainers.image.source="https://github.com/redzacmx3/BearMetal"

WORKDIR /app
COPY bearmetal.py abgleich.json abgleich.beispiel.json ./
COPY bearmetal_lib ./bearmetal_lib

# BEARMETAL_DATA muss in compose.yml auf den Host-Pfad des Daten-Volumes zeigen (gleicher Pfad innen und außen).
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    BEARMETAL_DATA=/srv/bearmetal

EXPOSE 8090
ENTRYPOINT ["python3", "/app/bearmetal.py"]
CMD ["serve", "--port", "8090"]
