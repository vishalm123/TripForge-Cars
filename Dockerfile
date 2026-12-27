FROM python:3.14-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /bin/uv

COPY pyproject.toml uv.lock ./

RUN uv sync --locked --no-dev

COPY ./app ./app



# Run as a normal user. Files above stay owned by root, so the app can't change its own code.
RUN useradd --create-home --uid 1000 rentmock
USER rentmock

EXPOSE 3002

CMD ["/app/.venv/bin/gunicorn", "--bind", "0.0.0.0:3002", "--workers", "2", "app:create_app()"]