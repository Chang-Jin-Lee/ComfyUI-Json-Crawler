FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl dumb-init \
    chromium chromium-driver xvfb \
    openssh-client \
    && rm -rf /var/lib/apt/lists/*

# tzdata for Asia/Seoul with no prompt
RUN ln -snf /usr/share/zoneinfo/Asia/Seoul /etc/localtime && echo "Asia/Seoul" > /etc/timezone

WORKDIR /app

COPY app/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# copy code as a package under /app/app so `python -m app.main` works
COPY app /app/app

# data dir
RUN mkdir -p /app/data/input /app/data/output /app/data/ssh

ENTRYPOINT ["/usr/bin/dumb-init", "--"]
CMD ["python", "-m", "app.main"]
