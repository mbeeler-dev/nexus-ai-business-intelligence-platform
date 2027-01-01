FROM python:3.13-slim
RUN pip install --no-cache-dir uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
# Kept in the image, so search works without downloading anything when it starts.
COPY app/__init__.py app/config.py app/
COPY app/services/__init__.py app/services/embeddings.py app/services/
RUN NEXUS_JWT_SECRET=only-needed-to-read-settings-here python -m app.services.embeddings
COPY . .
RUN useradd --no-create-home nexus
USER nexus
EXPOSE 8000
# One process on purpose: agents and workflows run inside it.
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed.load && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
