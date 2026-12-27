"""Validate gateway artifacts emitted by an actual Ansible preparation run."""
import argparse
import pathlib
import re
import xml.etree.ElementTree as ET

import yaml


def verify(args):
    root = args.directory
    xml = ET.parse(root / "ossec.conf.fragment.xml").getroot()
    assert xml.tag == "ossec_config"
    assert xml.find("client") is None and xml.find("agent") is None
    assert xml.find("active-response") is None
    inventory = xml.find("wodle[@name='syscollector']")
    for key in ("packages", "os", "network", "processes", "users", "groups", "services"):
        assert inventory.findtext(key) == "yes", key
    assert xml.findtext("sca/policies/policy") == str(root / "iiot-sca.yml")
    fim = xml.findall("syscheck/directories")
    assert fim and all(x.get("report_changes") == "no" for x in fim)
    files = [x.findtext("location") for x in xml.findall("localfile")]
    assert "/var/log/audit/audit.log" in files
    assert args.iiot_log in files
    assert not any("/var/lib/docker" in x or "/flows.json" in x for x in files)
    assert (args.suricata_path in files) == args.suricata
    assert (xml.find("wodle[@name='docker-listener']") is not None) == args.docker
    prefix_filters = [x.text for x in xml.findall("localfile/filter") if x.get("field") == "MESSAGE"]
    assert any(x.startswith("^IIOT_CONTAINER_POLICY:") for x in prefix_filters) == args.container_policy
    assert any(x.endswith("([ :]|$)") for x in prefix_filters) == args.nftables
    if args.suricata:
        assert files.count(args.suricata_path) == 1
        assert xml.find("localfile[location='%s']/log_format" % args.suricata_path).text == "json"
    policy = yaml.safe_load((root / "iiot-sca.yml").read_text())
    assert policy["policy"]["id"] == "iiot-gateway"
    checks = policy["checks"]
    assert len({c["id"] for c in checks}) == len(checks)
    assert all(c["id"] >= 100000 and c["title"] and c["rules"] for c in checks)
    assert any("cloud segmentation guard" in c["title"] for c in checks)
    assert any("Suricata" in c["title"] for c in checks) == args.suricata
    assert any("Mosquitto" in c["title"] for c in checks) == args.secure_mqtt
    lines = (root / "iiot-audit.rules").read_text().splitlines()
    rules = [line for line in lines if line.strip() and not line.startswith("#")]
    assert rules and all(re.fullmatch(r"-w /[^ ]+ -p wa -k iiot_security_config", line) for line in rules)
    print("PASS: staged Raspberry Pi gateway XML, SCA policy and audit rules")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=pathlib.Path)
    parser.add_argument("--iiot-log", required=True)
    parser.add_argument("--suricata-path", default="/var/log/iiot-suricata/eve.json")
    for option in ("suricata", "nftables", "docker", "secure-mqtt", "container-policy"):
        parser.add_argument(f"--{option}", action="store_true")
    verify(parser.parse_args())
