#!/usr/bin/env bash
# Pi-local entry point. No other repository and no remote Docker context.
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
unset DOCKER_CONTEXT COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_ENV_FILES
export DOCKER_HOST=unix:///var/run/docker.sock COMPOSE_DISABLE_ENV_FILE=1
net=(-i raspberry-host/host.ini -i ovs-host/host.ini)
case "${1:-prepare}" in
  prepare)
    mode=${2:-prepare}
    [[ $mode == prepare || $mode == insecure || $mode == secure ]] || exit 2
    args=(-e "lab_mode=$mode")
    if [[ -n ${3:-} ]]; then
      [[ $3 =~ ^[0-9a-f]{64}$ ]] || exit 2
      args+=(-e "expected_ca=$3")
    fi
    ansible-playbook "${net[@]}" prepare.yaml -K "${args[@]}"
    ;;
  monitoring|monitoring-verify|monitoring-activate|monitoring-install|monitoring-remove)
    export ANSIBLE_ROLES_PATH="$PWD/wazuh/roles"
    monitor=(-i suricata/host.ini -i wazuh/host.ini -K
      -e '{"wazuh_collect_suricata":true,"wazuh_collect_container_policy":true,"wazuh_collect_nftables":true}')
    case "$1" in
      monitoring-install)
        [[ ${2:-} =~ ^4\.14\.[0-9]+-[0-9]+$ ]] || { echo 'Specify the exact compatible Wazuh package version (4.14.x-y).' >&2; exit 2; }
        monitor+=(wazuh/playbooks/install.yaml -e "wazuh_package_version=$2") ;;
      monitoring-verify)
        exec ansible-playbook "${monitor[@]}" suricata/playbooks/verify.yaml wazuh/playbooks/verify.yaml wazuh/playbooks/agent.yaml -e monitor_operation=check ;;
      monitoring-activate)
        exec ansible-playbook "${monitor[@]}" suricata/playbooks/verify.yaml wazuh/playbooks/verify.yaml wazuh/playbooks/agent.yaml -e monitor_operation=activate ;;
      monitoring-remove)
        exec ansible-playbook "${monitor[@]}" wazuh/playbooks/agent.yaml -e monitor_operation=remove ;;
    esac
    exec ansible-playbook "${monitor[@]}" suricata/playbooks/up.yaml wazuh/playbooks/up.yaml wazuh/playbooks/verify.yaml wazuh/playbooks/agent.yaml
    ;;
  insecure)
    cd insecure
    ansible-playbook up.yaml -K
    ;;
  network)
    # All application teardown is separate from network setup so the new
    # access ports are created only after the old containers release them.
    ansible-playbook "${net[@]}" -i gateway/host.ini -i wifi-ap/host.ini -K \
      gateway/playbooks/cloud-down.yaml wifi-ap/playbooks/down.yaml gateway/playbooks/down.yaml secure/switch.yaml
    ansible-playbook "${net[@]}" secure/network/pi-up.yaml -K
    if systemctl is-active --quiet iiot-suricata.service; then
      ansible-playbook -i suricata/host.ini suricata/playbooks/up.yaml -K
    fi
    ;;
  rollback)
    sudo env IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/gateway" bash secure/lifecycle.sh down
    if [[ -e /etc/iiot-s2.nft ]]; then
      ansible-playbook "${net[@]}" secure/network/down.yaml -K -e confirm_remove_policy=true
      if systemctl is-active --quiet iiot-suricata.service; then
        ansible-playbook -i suricata/host.ini suricata/playbooks/up.yaml -K
      fi
    fi
    ;;
  live) ansible-playbook "${net[@]}" secure/network/live.yaml -K ;;
  preflight|up|verify|down)
    sudo env IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/gateway" bash secure/lifecycle.sh "$1"
    ;;
  *) echo 'Usage: bash stack.sh prepare|insecure|network|rollback|preflight|up|verify|live|down|monitoring[-install VERSION|-verify|-activate|-remove]' >&2; exit 2 ;;
esac
