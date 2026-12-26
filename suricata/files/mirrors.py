#!/usr/bin/env python3
"""Manage only explicitly owned passive mirror ports; never clear bridge mirrors."""
import argparse
import fcntl
import json
import pathlib
import re
import subprocess
import sys

OWNER = "iiot-suricata"
BRIDGE_OWNER = "iiot-lab-gateway"


def run(*argv, check=True):
    return subprocess.run(argv, check=check, text=True, capture_output=True)


def ovs(*argv):
    return run("ovs-vsctl", "--timeout=5", *argv).stdout


def decode(value):
    if isinstance(value, list) and len(value) == 2:
        kind, data = value
        if kind == "uuid":
            return data
        if kind == "set":
            return [decode(x) for x in data]
        if kind == "map":
            return dict(data)
    return value


def records(table, columns):
    obj = json.loads(ovs("--format=json", "--columns=" + ",".join(columns), "list", table))
    result = {}
    for raw in obj["data"]:
        row = dict(zip(obj["headings"], map(decode, raw)))
        if row["name"] in result:
            raise RuntimeError(f"Duplicate {table} name: {row['name']}")
        result[row["name"]] = row
    return result


def refs(value):
    return value if isinstance(value, list) else [value]


def snapshot():
    return (
        records("Bridge", ["_uuid", "name", "external_ids", "ports", "mirrors"]),
        records("Port", ["_uuid", "name", "external_ids", "interfaces"]),
        records("Interface", ["_uuid", "name", "external_ids", "type", "mtu_request"]),
        records("Mirror", ["_uuid", "name", "external_ids", "select_all", "output_port"]),
    )


def load_specs(path):
    specs = json.loads(pathlib.Path(path).read_text())["mirrors"]
    if not specs:
        raise ValueError("No configured mirror")
    for spec in specs:
        for key in ("bridge", "port", "mirror"):
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,15}", spec[key]):
                raise ValueError(f"Invalid {key}: {spec[key]}")
        if spec["port"] == spec["bridge"] or not 576 <= int(spec["mtu"]) <= 9000:
            raise ValueError("Invalid mirror port/MTU")
    for key in ("bridge", "port", "mirror"):
        if len({s[key] for s in specs}) != len(specs):
            raise ValueError(f"Duplicate configured {key}")
    return specs


def inspect(spec, *, allow_missing_bridge=False):
    """Refuse collisions/foreign ownership or unexpected references."""
    bridges, ports, interfaces, mirrors = snapshot()
    b = bridges.get(spec["bridge"])
    p = ports.get(spec["port"])
    i = interfaces.get(spec["port"])
    m = mirrors.get(spec["mirror"])
    if b is None:
        if allow_missing_bridge and not (p or i or m):
            return False, False
        raise RuntimeError(f"Missing bridge: {spec['bridge']}")
    if b["external_ids"].get("iiot-owner") != BRIDGE_OWNER:
        raise RuntimeError(f"Refusing non-gateway bridge: {spec['bridge']}")
    if bool(p) != bool(i):
        raise RuntimeError(f"Inconsistent port/interface: {spec['port']}")
    for obj in (p, i, m):
        if obj and obj["external_ids"].get("iiot-owner") != OWNER:
            raise RuntimeError(f"Foreign object collision: {obj['name']}")
    if p:
        if p["_uuid"] not in refs(b["ports"]) or refs(p["interfaces"]) != [i["_uuid"]]:
            raise RuntimeError(f"Unexpected attachment: {spec['port']}")
        if i["type"] != "internal" or refs(i["mtu_request"]) != [int(spec["mtu"])]:
            raise RuntimeError(f"Unexpected interface configuration: {spec['port']}")
        # A foreign mirror must not reference the output port.
        for other in mirrors.values():
            if other["name"] != spec["mirror"] and p["_uuid"] in refs(other["output_port"]):
                raise RuntimeError("Output port used by another mirror")
    elif not allow_missing_bridge and run("ip", "link", "show", "dev", spec["port"], check=False).returncode == 0:
        raise RuntimeError(f"Foreign Linux interface: {spec['port']}")
    if m:
        if not p or m["_uuid"] not in refs(b["mirrors"]) or not m["select_all"] or refs(m["output_port"]) != [p["_uuid"]]:
            raise RuntimeError(f"Unexpected mirror configuration: {spec['mirror']}")
        if any(m["_uuid"] in refs(other["mirrors"]) for other in bridges.values() if other["_uuid"] != b["_uuid"]):
            raise RuntimeError("Mirror used by another bridge")
    return bool(p), bool(m)


def activate(spec):
    have_port, have_mirror = inspect(spec)
    changed = False
    if not have_port:
        ovs(
            "--", "add-port", spec["bridge"], spec["port"],
            "--", "set", "Port", spec["port"], f"external_ids:iiot-owner={OWNER}",
            "--", "set", "Interface", spec["port"], "type=internal",
            f"mtu_request={int(spec['mtu'])}", f"external_ids:iiot-owner={OWNER}",
            "--", "--id=@p", "get", "Port", spec["port"],
            "--", "--id=@m", "create", "Mirror", f"name={spec['mirror']}",
            "select-all=true", "output-port=@p", f"external_ids:iiot-owner={OWNER}",
            "--", "add", "Bridge", spec["bridge"], "mirrors", "@m",
        )
        changed = True
    elif not have_mirror:
        ovs("--", "--id=@p", "get", "Port", spec["port"],
            "--", "--id=@m", "create", "Mirror", f"name={spec['mirror']}",
            "select-all=true", "output-port=@p", f"external_ids:iiot-owner={OWNER}",
            "--", "add", "Bridge", spec["bridge"], "mirrors", "@m")
        changed = True
    # Only mutate our mirror output interface, never the bridge or physical NIC.
    inspect(spec)
    dev = spec["port"]
    ipv6 = pathlib.Path("/proc/sys/net/ipv6/conf") / dev / "disable_ipv6"
    if ipv6.is_file() and ipv6.read_text().strip() != "1":
        ipv6.write_text("1")
        changed = True
    addr = json.loads(run("ip", "-j", "addr", "show", "dev", dev).stdout)[0]
    if addr.get("addr_info"):
        run("ip", "addr", "flush", "dev", dev)
        changed = True
    if "UP" not in addr["flags"] or "PROMISC" not in addr["flags"]:
        run("ip", "link", "set", "dev", dev, "up", "promisc", "on")
        changed = True
    return changed


def verify(spec):
    if inspect(spec) != (True, True):
        raise RuntimeError(f"Missing mirror: {spec['mirror']}")
    dev = spec["port"]
    addr = json.loads(run("ip", "-j", "addr", "show", "dev", dev).stdout)[0]
    if addr.get("addr_info") or "UP" not in addr["flags"]:
        raise RuntimeError(f"Capture interface must be up and unnumbered: {dev}")
    link = json.loads(run("ip", "-s", "-j", "link", "show", "dev", dev).stdout)[0]
    rx = link.get("stats64", link.get("stats", {})).get("rx", {})
    return {"bridge": spec["bridge"], "interface": dev, "rx_packets": rx.get("packets"), "rx_bytes": rx.get("bytes")}


def deactivate(spec):
    have_port, have_mirror = inspect(spec, allow_missing_bridge=True)
    ops = []
    if have_mirror:
        m = snapshot()[3][spec["mirror"]]
        ops.extend(["--", "remove", "Bridge", spec["bridge"], "mirrors", m["_uuid"]])
    if have_port:
        ops.extend(["--", "del-port", spec["bridge"], spec["port"]])
    if ops:
        ovs(*ops)
    return bool(ops)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preflight", "up", "verify", "down"])
    parser.add_argument("config")
    args = parser.parse_args()
    specs = load_specs(args.config)
    with open("/run/lock/iiot-suricata-mirrors.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Preflight every bridge before mutating any of them.
        for spec in specs:
            inspect(spec, allow_missing_bridge=args.action == "down")
        changed = False
        result = []
        if args.action == "up":
            for spec in specs:
                changed |= activate(spec)
            result = [verify(spec) for spec in specs]
        elif args.action == "verify":
            result = [verify(spec) for spec in specs]
        elif args.action == "down":
            for spec in specs:
                changed |= deactivate(spec)
        print(json.dumps({"changed": changed, "capture": result}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        print(f"IIoT mirror error: {exc}", file=sys.stderr)
        if isinstance(exc, subprocess.CalledProcessError):
            print(exc.stderr, file=sys.stderr)
        sys.exit(1)
