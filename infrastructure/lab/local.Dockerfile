FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /opt/sentinel
COPY requirements-local.lock /tmp/local.lock
RUN pip install --no-cache-dir -r /tmp/local.lock
COPY sentinel_core /opt/sentinel/sentinel_core
COPY sentinel_remote /opt/sentinel/sentinel_remote
COPY sentinel_pull /opt/sentinel/sentinel_pull
COPY infrastructure/lab/ftps_server.py /opt/sentinel/ftps_server.py
USER 1000:1000
