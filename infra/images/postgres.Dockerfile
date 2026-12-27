# PostgreSQL, with what copies it and the files away from the server. The same image does the
# copying and the restoring, so the versions always fit.
FROM rclone/rclone:1.76 AS rclone

FROM postgres:18.7-trixie
RUN apt-get update && apt-get install -y --no-install-recommends pgbackrest ca-certificates \
  && rm -rf /var/lib/apt/lists/* /etc/pgbackrest /etc/pgbackrest.conf
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
COPY --chmod=755 infra/hosted/backup/*.sh /usr/local/bin/
RUN install -d -o postgres -g postgres /measures /aside /var/log/pgbackrest /var/spool/pgbackrest
