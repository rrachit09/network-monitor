#!/bin/sh
set -e
chmod 700 "$TARGET_DIR/root" "$TARGET_DIR/root/.ssh"
chmod 600 "$TARGET_DIR/root/.ssh/authorized_keys"
