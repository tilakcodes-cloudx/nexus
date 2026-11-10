FROM python:3.12-slim AS builder
ENV PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt gunicorn
# kubectl, pinned by sha256: the build fails if the download differs. Lands in /usr/local/bin.
RUN mkdir -p /install/bin && python -c "import urllib.request, hashlib; d = urllib.request.urlopen('https://dl.k8s.io/release/v1.36.3/bin/linux/amd64/kubectl', timeout=180).read(); h = hashlib.sha256(d).hexdigest(); assert h == 'ebbd080e7c2e275093b55915722043257eb24004363e20acb3c4d71919f88336', h; open('/install/bin/kubectl', 'wb').write(d)" && chmod 755 /install/bin/kubectl

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /install /usr/local
COPY . .
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "180", "nexus_core.wsgi:application"]
