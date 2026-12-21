FROM python:3.12-slim
WORKDIR /opt/sentinel
COPY receiver/requirements.lock /tmp/requirements.lock
RUN pip install --no-cache-dir -r /tmp/requirements.lock
COPY receiver /opt/sentinel/receiver
COPY sentinel_core /opt/sentinel/sentinel_core
COPY sentinel_remote /opt/sentinel/sentinel_remote
COPY storage /opt/sentinel/storage
USER 1000:1000
CMD ["python", "-m", "uvicorn", "receiver.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8443", "--ssl-keyfile", "/tls/server.key", "--ssl-certfile", "/tls/server.crt", "--ssl-version", "17", "--no-access-log", "--no-proxy-headers", "--limit-concurrency", "16", "--timeout-keep-alive", "5"]
