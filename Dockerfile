FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
COPY scripts ./scripts

RUN pip install --no-cache-dir . && \
    mkdir -p /data && \
    bibleome init --db /data/bibleome.db

ENV BIBLEOME_DB_URL=sqlite:////data/bibleome.db
ENV BIBLEOME_HOST=0.0.0.0
ENV BIBLEOME_PORT=8080

EXPOSE 8080
CMD ["bibleome", "serve", "--host", "0.0.0.0", "--port", "8080"]
