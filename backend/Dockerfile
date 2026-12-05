# The API and the worker share this image; the worker runs it with `python -m pulso.worker`.
FROM python:3.12-slim AS build
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --system --uid 10001 pulso
COPY --from=build /install /usr/local
WORKDIR /app
COPY alembic.ini ./
COPY migrations ./migrations
USER pulso
EXPOSE 8000
# Applies migrations, then serves. PULSO_FORWARDED_ALLOW_IPS lists the proxies whose
# X-Forwarded-For is believed (ADR-0007); keep the API unreachable except through them.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn pulso.api.app:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips \"${PULSO_FORWARDED_ALLOW_IPS:-127.0.0.1}\""]
