#!/bin/sh
# Runs the service as the unprivileged user "book" (uid 10001). Started as root, the default, it
# first hands the data folder to that user and then drops root for good. Started as any other user
# (docker run --user), it runs as that user and the data folder must already be writable.
set -e
umask 077  # new files and folders: nobody but the service can read them
if [ "$(id -u)" = "0" ]; then
  d="${DATA_DIR:-/data}"
  mkdir -p "$d"
  find "$d" -depth ! -user book -exec chown -h book:book {} +
  exec setpriv --reuid=10001 --regid=10001 --clear-groups "$@"
fi
exec "$@"
