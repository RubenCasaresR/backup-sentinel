FROM mariadb:11.4@sha256:221c31c85c2243416cd7067326bc803694243bcf1d1edd3e655bee3e3124a476
USER root
RUN apt-get update && apt-get install -y --no-install-recommends bash python3 jq tar gzip coreutils util-linux curl shellcheck ca-certificates age openssl time && rm -rf /var/lib/apt/lists/*
COPY . /opt/sentinel
RUN chmod 755 /opt/sentinel/agent/bin/backup-sentinel /opt/sentinel/agent/bin/sentinel-remote /opt/sentinel/agent/bin/neubox-preflight /opt/sentinel/agent/bin/sentinel-publish
USER 1000:1000
ENTRYPOINT []
