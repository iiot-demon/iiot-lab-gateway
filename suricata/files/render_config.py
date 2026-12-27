#!/usr/bin/env python3
"""Adapt the installed Suricata version's defaults; no upstream file changes."""
import argparse
import ipaddress
import json
import pathlib
import yaml


def group(values):
    if not values:
        raise ValueError("Empty address group")
    return "[" + ",".join(str(ipaddress.ip_network(x, strict=False)) for x in values) + "]"


def render(stock, settings, config_dir, log_dir):
    cfg = yaml.safe_load(stock)
    cfg["default-log-dir"] = log_dir
    cfg["default-rule-path"] = config_dir + "/rules"
    cfg["rule-files"] = ["iiot.rules"]
    addresses = cfg.setdefault("vars", {}).setdefault("address-groups", {})
    for name, ips in settings["groups"].items():
        addresses[name] = group(ips)
    cfg.setdefault("app-layer", {}).setdefault("protocols", {}).setdefault("modbus", {}).update({
        "enabled": True, "detection-ports": {"dp": "[502,5020]"}
    })
    if settings.get("profile") == "secure":
        # Explicit TLS detection on non-standard laboratory ports.
        cfg["app-layer"]["protocols"].setdefault("tls", {})["enabled"] = True
        cfg["app-layer"]["protocols"].setdefault("mqtt", {})["enabled"] = True
    cfg["af-packet"] = [
        {"interface": spec["port"], "threads": 1, "cluster-id": 51 + n,
         "cluster-type": "cluster_flow", "defrag": True, "use-mmap": True,
         "tpacket-v3": True}
        for n, spec in enumerate(settings["mirrors"])
    ]
    # Passive only; no copy-mode/copy-iface, NFQUEUE or IPS rules.
    cfg["outputs"] = [
        {"eve-log": {"enabled": True, "filetype": "regular", "filename": "eve.json",
                     "types": [{"alert": {"payload": False, "payload-printable": False,
                                          "packet": False, "metadata": False,
                                          "http-body": False, "http-body-printable": False,
                                          "tagged-packets": False}}]}},
        {"stats": {"enabled": True, "filename": "stats.log", "totals": True, "threads": False}}
    ]
    cfg.setdefault("stats", {})["enabled"] = True
    cfg["stats"]["interval"] = 30
    # Keep packaged configuration otherwise intact, including version-specific parser defaults.
    return "%YAML 1.1\n---\n" + yaml.safe_dump(cfg, sort_keys=False, explicit_start=False)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("stock")
    p.add_argument("settings")
    p.add_argument("config_dir")
    p.add_argument("log_dir")
    args = p.parse_args()
    print(render(pathlib.Path(args.stock).read_text(), json.loads(pathlib.Path(args.settings).read_text()),
                 args.config_dir, args.log_dir), end="")


if __name__ == "__main__":
    main()
