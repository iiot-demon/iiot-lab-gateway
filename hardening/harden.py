#!/usr/bin/env python3
"""Opt-in, transactional Raspberry Pi host baseline. Never run on another host."""
import argparse
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile

STATE = Path("/var/lib/iiot-pi-hardening")
MANAGED = Path("/etc/iiot-pi-hardening")
UNIT = "iiot-pi-host-firewall.service"
TIMER = "iiot-pi-hardening-rollback.timer"
ROLLBACK = "iiot-pi-hardening-rollback.service"
TABLE = "iiot_pi_host"
SSH = Path("/etc/ssh/sshd_config.d/00-iiot-pi-hardening.conf")
SUDO = Path("/etc/sudoers.d/99-iiot-pi-hardening")
SYSCTL = Path("/etc/sysctl.d/99-iiot-pi-hardening.conf")
JOURNAL = Path("/etc/systemd/journald.conf.d/99-iiot-pi-hardening.conf")
CORE = Path("/etc/systemd/coredump.conf.d/99-iiot-pi-hardening.conf")
RULES = MANAGED / "host.nft"
AUDIT = Path("/etc/audit/rules.d/60-iiot-pi-hardening.rules")
WATCH_PATHS = (MANAGED, SSH, SUDO, SYSCTL, JOURNAL, CORE, AUDIT)
UNIT_PATH = Path("/etc/systemd/system") / UNIT
TIMER_PATH = Path("/etc/systemd/system") / TIMER
ROLLBACK_PATH = Path("/etc/systemd/system") / ROLLBACK
SSH_POLICY = {
    "PermitRootLogin": "no", "PasswordAuthentication": "no",
    "KbdInteractiveAuthentication": "no", "PubkeyAuthentication": "yes",
    "PermitEmptyPasswords": "no", "X11Forwarding": "no",
    "AllowAgentForwarding": "no",
}
# Never change routing, rp_filter, IPv6 availability, BPF or module availability.
SYS_MIN = {
    "kernel.randomize_va_space": 2, "kernel.kptr_restrict": 2,
    "kernel.dmesg_restrict": 1, "kernel.yama.ptrace_scope": 1,
    "fs.protected_hardlinks": 1, "fs.protected_symlinks": 1,
    "fs.protected_fifos": 2, "fs.protected_regular": 2,
    "net.ipv4.tcp_syncookies": 1,
}
SYS_ZERO = ["fs.suid_dumpable"] + [
    f"net.ipv4.conf.{scope}.{key}"
    for scope in ("all", "default")
    for key in ("accept_redirects", "secure_redirects", "send_redirects", "accept_source_route")
] + [
    f"net.ipv6.conf.{scope}.{key}"
    for scope in ("all", "default")
    for key in ("accept_redirects", "accept_source_route")
]
WATCH_SERVICES = ("ssh.service", "NetworkManager.service", "docker.service",
                  "openvswitch-switch.service", "iiot-cloud-guard.service",
                  "iiot-suricata.service", "wazuh-agent.service", "tailscaled.service")
PACKAGES = ["auditd", "nftables", "apparmor-utils", "smartmontools", "debsums"]
IO_ERRORS = re.compile(r"EXT4-fs (?:error|.*remounting filesystem read-only)|"
                       r"Buffer I/O error|I/O error, dev|blk_update_request: I/O error|"
                       r"critical medium error|under-voltage detected|voltage normalised",
                       re.I)
ENV = {**os.environ, "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
for variable in ("DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH"):
    ENV.pop(variable, None)


class Refused(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise Refused(message)


def run(*argv, check=True, timeout=60):
    p = subprocess.run([str(x) for x in argv], text=True, capture_output=True,
                       env=ENV, timeout=timeout)
    if check and p.returncode:
        raise Refused(f"{argv[0]} failed ({p.returncode}): {p.stderr.strip() or p.stdout.strip()}")
    return p


def out(*argv):
    return run(*argv).stdout.strip()


def active(name):
    return run("systemctl", "is-active", "--quiet", name, check=False).returncode == 0


def pi_only():
    require(os.geteuid() == 0, "Run this Pi-local script with sudo.")
    model = Path("/proc/device-tree/model")
    require(model.is_file() and "Raspberry Pi" in model.read_text(errors="replace"),
            "This profile may only modify a physical Raspberry Pi.")
    require(Path("/etc/debian_version").is_file() and Path("/run/systemd/system").is_dir(),
            "Debian/Raspberry Pi OS with systemd required.")
    require(not STATE.is_symlink() and not MANAGED.is_symlink(), "State path is a symlink.")


def health():
    for path in ("/", "/usr", "/etc", "/var", "/var/log"):
        opts = out("findmnt", "-n", "-o", "OPTIONS", "--target", path).split(",")
        require("rw" in opts and "ro" not in opts, f"{path} is not writable; recover storage first.")
    require(shutil.disk_usage("/var").free >= 1024**3, "At least 1 GiB free in /var required.")
    log = out("dmesg")
    require(not IO_ERRORS.search(log), "Current boot contains storage/power errors; recover and reboot first.")
    for counter in Path("/sys/fs/ext4").glob("*/errors_count"):
        require(int(counter.read_text().strip()) == 0, f"{counter} reports filesystem errors.")
    if shutil.which("vcgencmd", path=ENV["PATH"]):
        result = out("vcgencmd", "get_throttled")
        match = re.fullmatch(r"throttled=(0x[0-9a-fA-F]+)", result)
        require(match and not int(match.group(1), 16) & 0x10001,
                f"Pi undervoltage current/history in this boot: {result}")
    print("PASS storage/power preflight (not proof of physical media capacity or health)")


def prerequisites():
    for cmd in ("nft", "sshd", "visudo", "auditctl", "sysctl", "systemctl", "ss",
                "ip", "ssh-keygen", "systemd-analyze", "findmnt"):
        require(shutil.which(cmd, path=ENV["PATH"]), f"Missing {cmd}; run prepare or install prerequisites.")
    require(active("ssh.service") and not active("ssh.socket"),
            "Require existing ssh.service (socket activation must be reviewed separately).")
    require(active("auditd.service"), "auditd must be active; run prepare.")
    require(re.search(r"^enabled\s+1$", out("auditctl", "-s"), re.M),
            "Audit must be enabled and mutable (not immutable or disabled).")
    require(out("systemctl", "is-enabled", "auditd.service") == "enabled", "Enable auditd before applying.")
    for file in Path("/etc/audit/rules.d").glob("*.rules"):
        require(not re.search(r"^\s*-e\s+2(?:\s|$)", file.read_text(), re.M),
                f"Immutable audit boot rules in {file}; review before installing rollback-capable watches.")
    out("sshd", "-t")
    out("visudo", "-c")
    check_sensitive_files()


def check_sensitive_files():
    for path in [Path("/etc/shadow"), Path("/etc/gshadow"), Path("/etc/sudoers"),
                 *Path("/etc/ssh").glob("ssh_host_*_key")]:
        if not path.exists():
            continue
        st = path.stat()
        require(path.is_file() and not path.is_symlink() and st.st_uid == 0
                and not (stat.S_IMODE(st.st_mode) & (0o077 if path.name.startswith("ssh_host_") else 0o037)),
                f"Investigate unsafe owner/mode for {path}")


def parse_allow(value):
    iface, sep, cidr = value.partition(",")
    require(sep and re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", iface) and iface not in ("lo", "br-sim", "br-cloud"),
            "Use IFACE,CIDR for a management interface, not an OT/cloud overlay.")
    net = ipaddress.ip_network(cidr, strict=False)
    require(net.prefixlen > 0 and not net.is_multicast and not net.is_unspecified,
            "Explicit management subnet or host required (not 0/0).")
    return iface, str(net)


def policy(args):
    require(args.admin and re.fullmatch(r"[a-z_][a-z0-9_-]*", args.admin),
            "Provide --admin with an existing non-root administrator.")
    admin = pwd.getpwnam(args.admin)
    require(admin.pw_uid != 0, "Named non-root administrator required.")
    require("sudo" in out("id", "-Gn", args.admin).split(), "Administrator must belong to sudo group.")
    keys = Path(admin.pw_dir) / ".ssh/authorized_keys"
    require(keys.is_file() and not keys.is_symlink() and keys.stat().st_uid == admin.pw_uid
            and not keys.stat().st_mode & 0o022, "Require a secure authorized_keys file for the administrator.")
    for directory in (Path(admin.pw_dir), keys.parent):
        require(directory.is_dir() and not directory.is_symlink() and directory.stat().st_uid == admin.pw_uid
                and not directory.stat().st_mode & 0o022, f"Unsafe SSH directory: {directory}")
    out("ssh-keygen", "-l", "-f", keys)
    allow = sorted(set(parse_allow(v) for v in args.ssh_allow))
    require(allow, "Specify one or more --ssh-allow IFACE,CIDR entries.")
    for iface, _ in allow:
        require(Path("/sys/class/net", iface).exists(), f"Unknown interface: {iface}")
    require(args.confirm_key_access, "Test a fresh key-only SSH login, then pass --confirm-key-access.")
    # Hard-coded existing OVS underlay defaults are explicit and overrideable.
    peer = ipaddress.IPv4Address(args.vxlan_peer)
    local = ipaddress.IPv4Address(args.vxlan_local)
    require(peer != local and not peer.is_multicast and not peer.is_unspecified,
            "Invalid VXLAN peer.")
    require(1 <= args.vxlan_port <= 65535, "Invalid VXLAN UDP port.")
    require(re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", args.vxlan_iface)
            and Path("/sys/class/net", args.vxlan_iface).exists(), "Invalid VXLAN interface.")
    # Respect actual SSH port(s), including local customizations.
    effective = dict(line.split(" ", 1) for line in out("sshd", "-T").splitlines() if " " in line)
    ports = [int(line.split()[1]) for line in out("sshd", "-T").splitlines() if line.startswith("port ")]
    require(ports and all(0 < p <= 65535 for p in ports), "Cannot determine SSH port.")
    require(effective.get("authorizedkeysfile", "").split() and
            any(x in (".ssh/authorized_keys", "%h/.ssh/authorized_keys") for x in effective["authorizedkeysfile"].split()),
            "Custom SSH key lookup; review manually.")
    check_ssh_layout()
    return dict(admin=args.admin, ssh_allow=allow, ssh_ports=sorted(set(ports)),
                vxlan_peer=str(peer), vxlan_local=str(local),
                vxlan_iface=args.vxlan_iface, vxlan_port=args.vxlan_port)


def check_ssh_layout():
    # OpenSSH uses the first value found; do not fight custom Include/Match policies.
    base = Path("/etc/ssh/sshd_config")
    for file in [base, *sorted(SSH.parent.glob("*.conf"))]:
        if file == SSH:
            continue
        require(file.is_file() and not file.is_symlink(), f"Unexpected SSH file: {file}")
        lines = [line.split("#", 1)[0].strip() for line in file.read_text().splitlines()]
        lines = [line for line in lines if line]
        if file == base:
            require(lines and lines[0].lower() == "include /etc/ssh/sshd_config.d/*.conf",
                    "Expected the standard Debian Include before other SSH settings.")
        for line in lines:
            key = re.split(r"[\s=]", line, maxsplit=1)[0].lower()
            require(key != "match", "SSH Match policy detected; review manually before applying.")
            require(key != "include" or (file == base and line.lower() == "include /etc/ssh/sshd_config.d/*.conf"),
                    "Custom SSH Include detected; review manually.")


def ssh_text():
    return "# Managed by iiot-pi-hardening\n" + "".join(f"{k} {v}\n" for k, v in SSH_POLICY.items())


def render_nft(p):
    ports = ", ".join(str(x) for x in p["ssh_ports"])
    rules = [
        f"table inet {TABLE}", f"flush table inet {TABLE}", f"table inet {TABLE} {{",
        "  chain input {", "    type filter hook input priority -5; policy drop;",
        '    iifname "lo" accept', "    ct state invalid counter drop",
        "    ct state established,related accept",
        "    ip protocol icmp accept", "    meta l4proto ipv6-icmp accept",
        # DHCP client traffic only; do not provide OT-side DHCP/DNS.
        '    iifname "wlan0" udp sport 67 udp dport 68 accept',
        '    iifname "wlan0" udp sport 547 udp dport 546 accept',
    ]
    for iface, net in p["ssh_allow"]:
        family = "ip" if ipaddress.ip_network(net).version == 4 else "ip6"
        rules.append(f'    iifname "{iface}" {family} saddr {net} tcp dport {{ {ports} }} counter accept')
    rules += [
        f'    iifname "{p["vxlan_iface"]}" ip saddr {p["vxlan_peer"]} ip daddr {p["vxlan_local"]} udp dport {p["vxlan_port"]} counter accept',
        '    iifname "br-sim" ip saddr 172.30.88.0/24 ip daddr 172.30.88.1 tcp dport 1883 counter accept',
        "    limit rate 4/second burst 8 packets log prefix \"iiot-host-drop: \"",
        "    counter drop", "  }",
        # Docker-published services can bypass INPUT via destination NAT.
        # Only the existing OT broker is permitted as a *new* published connection.
        "  chain published {", "    type filter hook forward priority -5; policy accept;",
        "    ct state established,related accept",
        '    iifname "br-sim" ip saddr 172.30.88.0/24 ct status dnat ct direction original meta l4proto tcp ct original ip daddr 172.30.88.1 ct original proto-dst 1883 counter accept',
        '    ct status dnat ct direction original limit rate 4/second burst 8 packets log prefix "iiot-dnat-drop: "',
        "    ct status dnat ct direction original counter drop",
        "  }", "}",
    ]
    return "\n".join(rules) + "\n"


def choose_sysctls():
    old, wanted = {}, {}
    # For IPv4 redirects, all/default alone do not cover pre-existing interfaces.
    zero = list(SYS_ZERO)
    for node in Path("/proc/sys/net/ipv4/conf").iterdir():
        if node.name not in ("all", "default") and re.fullmatch(r"[A-Za-z0-9_-]+", node.name):
            zero += [f"net.ipv4.conf.{node.name}.{key}" for key in ("accept_redirects", "secure_redirects", "send_redirects", "accept_source_route")]
    for node in Path("/proc/sys/net/ipv6/conf").glob("*"):
        if node.name not in ("all", "default") and re.fullmatch(r"[A-Za-z0-9_-]+", node.name):
            zero += [f"net.ipv6.conf.{node.name}.{key}" for key in ("accept_redirects", "accept_source_route")]
    for key in (*SYS_MIN, *zero):
        node = Path("/proc/sys", key.replace(".", "/"))
        if not node.exists():
            print(f"WARN kernel parameter unavailable: {key}")
            continue
        current = int(out("sysctl", "-n", key))
        if key == "kernel.yama.ptrace_scope" and current == 3:
            print("INFO preserving existing irreversible ptrace restriction")
            continue
        old[key] = current
        wanted[key] = max(current, SYS_MIN[key]) if key in SYS_MIN else (min(current, 0) if key.startswith("net.ipv6.") and key.endswith("accept_source_route") else 0)
    return old, wanted


def optional_interface_key(key):
    return bool(re.match(r"^net\.ipv[46]\.conf\.(?!all\.|default\.)[^.]+\.", key))


def write_new(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(path, flags, mode)
    with os.fdopen(fd, "w") as file:
        os.fchmod(file.fileno(), mode)
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(s):
    fd, tmp = tempfile.mkstemp(dir=STATE)
    with os.fdopen(fd, "w") as f:
        json.dump(s, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE / "state.json")
    fd = os.open(STATE, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def load():
    p = STATE / "state.json"
    require(p.is_file(), "No managed profile; run up first.")
    return json.loads(p.read_text())


def file_specs(p, wanted):
    return {
        str(SSH): (ssh_text(), 0o644),
        str(SUDO): ("# Managed by iiot-pi-hardening\nDefaults use_pty\nDefaults !pwfeedback\n", 0o440),
        str(SYSCTL): ("# Managed by iiot-pi-hardening\n" + "".join(f"{'-' if optional_interface_key(k) else ''}{k} = {v}\n" for k, v in wanted.items()), 0o644),
        str(JOURNAL): ("[Journal]\nStorage=persistent\nCompress=yes\nSystemMaxUse=128M\nSystemKeepFree=1G\nRuntimeMaxUse=64M\nMaxRetentionSec=14day\n", 0o644),
        str(CORE): ("[Coredump]\nStorage=none\nProcessSizeMax=0\n", 0o644),
        str(RULES): (render_nft(p), 0o600),
        str(AUDIT): ("".join(f"-w {path} -p wa -k iiot_pi_hardening\n" for path in WATCH_PATHS), 0o640),
        str(UNIT_PATH): (f"""[Unit]
Description=IIoT Pi host protection (owned nftables table only)
After=nftables.service
Before=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f {RULES}
ExecReload=/usr/sbin/nft -f {RULES}
ExecStop=-/usr/sbin/nft delete table inet {TABLE}
[Install]
WantedBy=multi-user.target
""", 0o644),
        str(ROLLBACK_PATH): (f"""[Unit]
Description=Rollback unconfirmed IIoT Pi host hardening
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 {STATE}/rollback.py rollback --automatic
""", 0o644),
        str(TIMER_PATH): (f"""[Unit]
Description=Rollback IIoT Pi host hardening unless explicitly confirmed
[Timer]
OnActiveSec=10min
AccuracySec=1s
Unit={ROLLBACK}
[Install]
WantedBy=timers.target
""", 0o644),
    }


def nft_snapshot():
    def normalize(x):
        if isinstance(x, dict):
            return {k: normalize(v) for k, v in x.items()
                    if k not in ("handle", "packets", "bytes")}
        if isinstance(x, list):
            return [normalize(v) for v in x if not (isinstance(v, dict) and "metainfo" in v)]
        return x
    return normalize(json.loads(out("nft", "-j", "list", "table", "inet", TABLE)))


def ssh_verify(p):
    out("sshd", "-t")
    expected = {k.lower(): v for k, v in SSH_POLICY.items()}
    for test in [(), ("-C", f"user={p['admin']},host=localhost,addr=127.0.0.1")]:
        effective = dict(line.split(" ", 1) for line in out("sshd", "-T", *test).splitlines() if " " in line)
        for key, value in expected.items():
            require(effective.get(key) == value, f"sshd effective {key} != {value}; conflicting configuration.")


def audit_paths():
    lines = out("auditctl", "-l").splitlines()
    return {path for path in WATCH_PATHS if any(
        (line.startswith(f"-w {path} ") or f" -F path={path} " in line)
        and ("-k iiot_pi_hardening" in line or "key=iiot_pi_hardening" in line)
        for line in lines)}


def effective_section(text, section):
    """Last assignment wins for the simple scalar journald/coredump settings."""
    values, current = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
        elif current == section and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def verify_logging():
    for path, section, expected in (
        ("systemd/journald.conf", "Journal",
         {"Storage": "persistent", "Compress": "yes", "SystemMaxUse": "128M",
          "SystemKeepFree": "1G", "RuntimeMaxUse": "64M", "MaxRetentionSec": "14day"}),
        ("systemd/coredump.conf", "Coredump", {"Storage": "none", "ProcessSizeMax": "0"}),
    ):
        observed = effective_section(out("systemd-analyze", "cat-config", path), section)
        for key, value in expected.items():
            require(observed.get(key) == value, f"Logging/coredump config overridden: {key}")
    require(active("systemd-journald.service"), "journald not running.")


def verify(s):
    require(s["phase"] in ("pending", "committed"), "Profile not fully applied; rollback first.")
    for path, sha in s["files"].items():
        require(Path(path).is_file() and digest(Path(path)) == sha, f"Missing or modified managed file: {path}")
    for path, mode in s["modes"].items():
        require(stat.S_IMODE(Path(path).stat().st_mode) == mode and Path(path).stat().st_uid == 0,
                f"Unexpected permissions: {path}")
    ssh_verify(s["policy"])
    out("visudo", "-c")
    check_sensitive_files()
    verify_logging()
    for key, value in s["wanted"].items():
        if optional_interface_key(key) and not Path("/proc/sys", key.replace(".", "/")).exists():
            continue
        current = int(out("sysctl", "-n", key))
        require(current >= value if key in SYS_MIN else current == value, f"Runtime sysctl drift: {key}")
    require(active(UNIT) and out("systemctl", "is-enabled", UNIT) == "enabled", "Host firewall not active/persistent.")
    require(nft_snapshot() == s["nft"], "Live owned firewall rules differ from applied policy.")
    require(active("auditd.service") and audit_paths() == set(WATCH_PATHS), "Audit watch missing.")
    for unit in s["services"]:
        require(active(unit), f"Previously active service no longer active: {unit}")
    print(f"PASS effective SSH, sudo, sysctl, owned firewall, audit and previously active services ({s['phase']})")


def rollback(s, automatic=False):
    if automatic and s["phase"] == "committed":
        print("Profile already confirmed; no rollback.")
        return
    if s["phase"] == "rolled_back":
        print("Already rolled back.")
        return
    errors = []
    def attempt(*args):
        try:
            run(*args)
        except (Refused, OSError, subprocess.SubprocessError) as e:
            errors.append(str(e))
    # Restore network access first, preserving other owners' tables.
    if active(UNIT):
        attempt("systemctl", "stop", UNIT)
    if s.get("firewall_started") and run("nft", "list", "table", "inet", TABLE, check=False).returncode == 0:
        attempt("nft", "delete", "table", "inet", TABLE)
    if UNIT_PATH.exists():
        attempt("systemctl", "disable", UNIT)
    if s.get("audit_started"):
        try:
            for path in audit_paths():
                attempt("auditctl", "-W", str(path), "-p", "wa", "-k", "iiot_pi_hardening")
        except Refused as e:
            errors.append(str(e))
    # Remove only this transaction's new drop-ins; existing foreign files were refused.
    for path in (SSH, SUDO, SYSCTL, JOURNAL, CORE, AUDIT, RULES, UNIT_PATH):
        if str(path) in s["files"]:
            try:
                path.unlink(missing_ok=True)
            except OSError as e:
                errors.append(str(e))
    if s.get("sysctl_started"):
        for key, previous in s["old"].items():
            if optional_interface_key(key) and not Path("/proc/sys", key.replace(".", "/")).exists():
                continue
            attempt("sysctl", "-w", f"{key}={previous}")
    if s.get("ssh_started"):
        attempt("sshd", "-t")
        attempt("systemctl", "reload", "ssh.service")
    if s.get("journal_started"):
        attempt("systemctl", "restart", "systemd-journald.service")
    if TIMER_PATH.exists():
        attempt("systemctl", "disable", "--now", TIMER)
    for path in (TIMER_PATH, ROLLBACK_PATH):
        if str(path) in s["files"]:
            try:
                path.unlink(missing_ok=True)
            except OSError as e:
                errors.append(str(e))
    attempt("systemctl", "daemon-reload")
    s["phase"] = "rollback_failed" if errors else "rolled_back"
    save(s)
    require(not errors, "Rollback incomplete; use physical console and retry rollback: " + "; ".join(errors))
    print("PASS previous host settings restored. Packages and collected logs retained.")


def apply(args):
    health()
    prerequisites()
    p = policy(args)
    if active("docker.service"):
        require(not out("docker", "--host", "unix:///var/run/docker.sock", "ps", "-q", "--filter", "label=com.docker.compose.project=iiot-gateway-s1"),
                "Stop the insecure gateway applications before enabling the secure host profile.")
    require(not (STATE / "state.json").exists(), "Existing transaction; verify, confirm or rollback it first.")
    old, wanted = choose_sysctls()
    specs = file_specs(p, wanted)
    for path in specs:
        require(not os.path.lexists(path), f"Refusing to overwrite existing file: {path}")
    require(not MANAGED.exists(), f"Existing {MANAGED}; inspect manually.")
    require(run("nft", "list", "table", "inet", TABLE, check=False).returncode != 0,
            "Existing nft table; refuse to take ownership.")
    require(not audit_paths(), "Existing audit watch; refuse to take ownership.")
    for unit in (UNIT, TIMER, ROLLBACK):
        require(out("systemctl", "show", "-p", "LoadState", "--value", unit) == "not-found",
                f"Foreign or stale unit: {unit}")
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "host.nft"
        f.write_text(render_nft(p))
        out("nft", "-c", "-f", f)
        f = Path(tmp) / "sudoers"
        f.write_text(specs[str(SUDO)][0])
        f.chmod(0o440)
        out("visudo", "-cf", f)
    s = dict(phase="applying", policy=p, old=old, wanted=wanted, files={}, modes={},
             services=[u for u in WATCH_SERVICES if active(u)])
    save(s)
    def install(path):
        data, mode = specs[str(path)]
        # Persist intent before creating; all target files were absent.
        s["files"][str(path)] = hashlib.sha256(data.encode()).hexdigest()
        s["modes"][str(path)] = mode
        save(s)
        write_new(path, data, mode)
    try:
        write_new(STATE / "rollback.py", Path(__file__).read_text(), 0o700)
        install(ROLLBACK_PATH)
        install(TIMER_PATH)
        out("systemctl", "daemon-reload")
        out("systemctl", "enable", "--now", TIMER)
        require(active(TIMER), "Rollback timer failed to arm.")
        MANAGED.mkdir(mode=0o700)
        for path in (SSH, SUDO, SYSCTL, JOURNAL, CORE, RULES, AUDIT, UNIT_PATH):
            install(path)
        ssh_verify(p)  # validate before reloading
        out("visudo", "-c")
        out("nft", "-c", "-f", RULES)
        s["sysctl_started"] = True
        save(s)
        out("sysctl", "-p", SYSCTL)
        s["journal_started"] = True
        save(s)
        out("systemctl", "restart", "systemd-journald.service")
        s["audit_started"] = True
        save(s)
        for path in WATCH_PATHS:
            out("auditctl", "-w", path, "-p", "wa", "-k", "iiot_pi_hardening")
        out("systemctl", "daemon-reload")
        s["firewall_started"] = True
        save(s)
        out("systemctl", "enable", "--now", UNIT)
        s["nft"] = nft_snapshot()
        s["ssh_started"] = True
        save(s)
        out("systemctl", "reload", "ssh.service")
        s["phase"] = "pending"
        save(s)
        verify(s)
        print("PENDING: test a NEW key-only SSH connection plus OT telemetry; run confirm within 10 minutes.")
    except BaseException:
        rollback(s)
        raise


def report():
    health()
    for cmd in [
        ("ss", "-lntup"), ("systemctl", "--failed", "--no-pager"),
        ("systemctl", "list-unit-files", "--type=service", "--state=enabled", "--no-pager"),
        ("aa-status",), ("auditctl", "-s"), ("timedatectl", "status"),
        ("dpkg", "--audit"), ("apt-mark", "showhold"), ("apt", "list", "--upgradable"),
        ("lsblk", "-o", "NAME,SIZE,MODEL,TRAN,FSTYPE,MOUNTPOINTS"),
    ]:
        if shutil.which(cmd[0], path=ENV["PATH"]):
            result = run(*cmd, check=False)
            print(f"--- {cmd[0]} ---\n{result.stdout}{result.stderr}")


def parser():
    a = argparse.ArgumentParser(description=__doc__)
    sp = a.add_subparsers(dest="action", required=True)
    sp.add_parser("preflight")
    prep = sp.add_parser("prepare")
    prep.add_argument("--confirm-healthy-storage", action="store_true")
    sp.add_parser("report")
    up = sp.add_parser("up")
    up.add_argument("--admin", required=True)
    up.add_argument("--ssh-allow", action="append", default=[], metavar="IFACE,CIDR")
    up.add_argument("--confirm-key-access", action="store_true")
    up.add_argument("--confirm-healthy-storage", action="store_true")
    up.add_argument("--vxlan-peer", default="192.168.10.2")
    up.add_argument("--vxlan-local", default="192.168.10.1")
    up.add_argument("--vxlan-iface", default="eth0")
    up.add_argument("--vxlan-port", default=4789, type=int)
    sp.add_parser("verify")
    c = sp.add_parser("confirm")
    c.add_argument("--confirm-access", action="store_true")
    b = sp.add_parser("rollback")
    b.add_argument("--automatic", action="store_true", help=argparse.SUPPRESS)
    sp.add_parser("reset", help="clear a successfully rolled-back transaction for reapplication")
    return a


def main():
    args = parser().parse_args()
    pi_only()
    if args.action == "preflight":
        health()
        prerequisites()
        return
    if args.action == "report":
        report()
        return
    if args.action == "prepare":
        require(args.confirm_healthy_storage, "Confirm healthy/replaced storage before installing packages.")
        health()
        require(not out("dpkg", "--audit"), "Incomplete dpkg transaction: recover manually on healthy media first.")
        run("apt-get", "update", timeout=600)
        run("apt-get", "install", "-y", "--no-upgrade", *PACKAGES, timeout=1800)
        out("systemctl", "enable", "--now", "auditd.service")
        prerequisites()
        print("PASS prerequisites installed; no OS upgrade scheduled.")
        return
    # Rollback intentionally bypasses the health checks: access recovery is urgent.
    if args.action == "up":
        require(args.confirm_healthy_storage, "Confirm healthy/replaced storage first.")
        health()
    STATE.mkdir(mode=0o700, exist_ok=True)
    require(STATE.stat().st_uid == 0 and stat.S_IMODE(STATE.stat().st_mode) == 0o700,
            "Unsafe state directory.")
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == "up":
            apply(args)
            return
        s = load()
        if args.action == "verify":
            verify(s)
        elif args.action == "confirm":
            require(args.confirm_access and s["phase"] == "pending" and active(TIMER),
                    "Confirm only after fresh key SSH and telemetry tests while timer is active.")
            verify(s)
            s["phase"] = "committed"
            save(s)
            out("systemctl", "disable", "--now", TIMER)
            print("PASS hardening confirmed and persistent.")
        elif args.action == "rollback":
            rollback(s, args.automatic)
        elif args.action == "reset":
            require(s["phase"] == "rolled_back", "Rollback must succeed before reset.")
            if MANAGED.exists():
                MANAGED.rmdir()  # refuse foreign files
            (STATE / "rollback.py").unlink(missing_ok=True)
            (STATE / "state.json").unlink()
            print("PASS transaction reset.")


if __name__ == "__main__":
    try:
        main()
    except (Refused, ValueError, KeyError, OSError, subprocess.SubprocessError) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)
