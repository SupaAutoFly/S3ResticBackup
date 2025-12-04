FROM alpine:3
RUN apk add --no-cache \
  python3 \
  ca-certificates \
  restic \
  fuse3 \
  py3-pyfuse3 \
  tzdata
RUN wget -qO - https://github.com/tigrisdata/tigrisfs/releases/download/v1.2.1/tigrisfs_1.2.1_linux_amd64.tar.gz | tar xz -C /usr/local/bin tigrisfs

# COPY --link tigrisfs /usr/local/bin/tigrisfs

RUN ln -s /usr/bin/fusermount3 /usr/bin/fusermount

COPY --chmod=755 scripts/backup.py /usr/local/bin/backup.py

VOLUME /config
VOLUME /cache
ENV XDG_CONFIG_HOME=/config
ENV XDG_CACHE_HOME=/cache
WORKDIR /data
CMD ["/usr/local/bin/backup.py"]
