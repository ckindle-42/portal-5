#!/bin/sh
set -e
# Fix volume mount ownership — Docker named volumes initialize as root:root,
# overriding the chown set during image build. Runs as root before dropping privileges.
if [ -d /app/data/hf_cache ]; then
    chown -R portal:portal /app/data/hf_cache 2>/dev/null || true
fi
if [ -d /app/data/generated ]; then
    chown -R portal:portal /app/data/generated 2>/dev/null || true
fi
# LanceDB volume (memory + RAG): files written as root (migrations, docker exec) otherwise
# make every later write by the portal user fail with "Permission denied".
if [ -d /app/data/portal5_lance ]; then
    chown -R portal:portal /app/data/portal5_lance 2>/dev/null || true
fi
# RAG KB sources volume: the evaluation scope creates per-run subdirectories under it.
if [ -d /app/data/portal5_kb_sources ]; then
    chown -R portal:portal /app/data/portal5_kb_sources 2>/dev/null || true
fi

# Proxmox secrets not mounted: container still starts, no empty .ssh dir, lab tools off.
have_ssh_key=0
have_known_hosts=0
if [ -f /run/secrets/proxmox_ssh_key ]; then
    have_ssh_key=1
fi
if [ -f /run/secrets/proxmox_known_hosts ]; then
    have_known_hosts=1
fi
if [ "$have_ssh_key" -eq 0 ] && [ "$have_known_hosts" -eq 0 ]; then
    echo "[portal-5] Proxmox lab tools are off: /run/secrets/proxmox_ssh_key and /run/secrets/proxmox_known_hosts are not mounted, so proxmox_node_exec and proxmox_container_exec cannot reach the lab."
fi
if [ "$have_ssh_key" -eq 1 ]; then
    mkdir -p /home/portal/.ssh
    cp /run/secrets/proxmox_ssh_key /home/portal/.ssh/id_ed25519
    chown -R portal:portal /home/portal/.ssh
    chmod 700 /home/portal/.ssh
    chmod 600 /home/portal/.ssh/id_ed25519
    export PROXMOX_SSH_KEY=/home/portal/.ssh/id_ed25519
fi
if [ "$have_known_hosts" -eq 1 ]; then
    mkdir -p /home/portal/.ssh
    cp /run/secrets/proxmox_known_hosts /home/portal/.ssh/known_hosts
    chown -R portal:portal /home/portal/.ssh
    chmod 700 /home/portal/.ssh
    chmod 644 /home/portal/.ssh/known_hosts
    export PROXMOX_SSH_KNOWN_HOSTS=/home/portal/.ssh/known_hosts
fi

# Drop to portal user and exec the service command. Non-login `su -s ... -c`
# preserves the current environment (incl. the PROXMOX_SSH_KEY/KNOWN_HOSTS
# overrides exported above) — only HOME/SHELL/USER get reset for the target user.
exec su -s /bin/sh -c 'exec "$0" "$@"' portal -- "$@"
