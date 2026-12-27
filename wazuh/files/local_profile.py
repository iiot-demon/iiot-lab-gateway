#!/usr/bin/env python3
"""Insert removable monitoring elements without rewriting agent identity or credentials."""
import argparse
import hashlib
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
from xml.parsers import expat

BEGIN = b"<!-- BEGIN IIOT GATEWAY V1 -->"
END = b"<!-- END IIOT GATEWAY V1 -->"
MANAGED = re.compile(re.escape(BEGIN) + rb"<!-- ([0-9a-f]{64}) -->(.*?)" + re.escape(END), re.S)


def unmanaged(match):
    if hashlib.sha256(match[2]).hexdigest().encode() != match[1]:
        raise ValueError("Manual edits inside a managed block")
    return b""


def original(data):
    clean, n = MANAGED.subn(unmanaged, data)
    if n != data.count(BEGIN) or n != data.count(END):
        raise ValueError("Invalid managed markers")
    return clean


def parse(data):
    # Wazuh permits several ossec_config elements. Preserve all original bytes,
    # including comments, leading declarations and non-ASCII text.
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("Unexpected XML declarations")
    body = re.sub(rb"^\s*<\?xml[^?]*\?>", b"", data, count=1)
    wrapped = b"<root>" + body + b"</root>"
    root = ET.fromstring(wrapped)
    if not len(root) or any(node.tag != "ossec_config" for node in root):
        raise ValueError("Expected ossec_config")
    # Match each element to its closing tag, ignoring XML-looking comments.
    parser = expat.ParserCreate()
    elements = iter(root.iter())
    stack, offsets = [], {}
    parser.StartElementHandler = lambda tag, attrs: stack.append(next(elements))
    def close(tag):
        offsets[stack.pop()] = parser.CurrentByteIndex - len(b"<root>") + len(data) - len(body)
    parser.EndElementHandler = close
    parser.Parse(wrapped, True)
    return root, offsets


def filters(node):
    return sorted((f.get("field", ""), f.get("type",""), f.text or "") for f in node.findall("filter"))


def render(data, fragment):
    base = original(data)
    root, offsets = parse(base)
    desired = ET.fromstring(fragment)
    if desired.tag != "ossec_config":
        raise ValueError("Invalid fragment")
    insertions = {}

    def add(parent, node):
        pos = offsets[parent]
        if not base[pos:].startswith(b"</"):
            raise ValueError("Cannot extend self-closing section")
        node.tail = None
        insertions.setdefault(pos, []).append(ET.tostring(node, encoding="utf-8"))

    def single(path):
        found = root.findall("ossec_config/" + path)
        if len(found) > 1:
            raise ValueError("Duplicate section")
        return found[0] if found else None

    for node in desired:
        if node.tag == "localfile":
            path, fmt = node.findtext("location"), node.findtext("log_format")
            if not path or fmt not in ("audit", "syslog", "json", "journald"):
                raise ValueError("Unsupported log source")
            matches = [f for f in root.findall("ossec_config/localfile")
                       if f.findtext("location","").strip() == path]
            if any(f.findtext("log_format","").strip() != fmt for f in matches):
                raise ValueError("Conflicting log format")
            if path == "journald":
                # A default unfiltered subscription already covers all filters.
                if any(not filters(f) or filters(f) == filters(node) for f in matches):
                    continue
            elif matches:
                if len(matches) != 1 or filters(matches[0]):
                    raise ValueError("Conflicting log source")
                continue
            add(root[0], node)
        elif node.tag == "wodle" and node.get("name") == "syscollector":
            current = single("wodle[@name='syscollector']")
            if current is None:
                add(root[0], node)
            elif current.findtext("disabled","no").strip() != "no" or current.findtext("packages","yes").strip() != "yes":
                raise ValueError("Package inventory disabled")
            elif current.find("packages") is None:
                add(current, node.find("packages"))
        elif node.tag == "syscheck":
            current = single("syscheck")
            if current is None:
                add(root[0], node)
                continue
            if current.findtext("disabled","no").strip() != "no":
                raise ValueError("FIM disabled")
            paths = {part.strip() for d in current.findall("directories") for part in (d.text or "").split(",")}
            for entry in node.findall("directories"):
                if entry.text not in paths:
                    add(current, entry)
        elif node.tag == "sca":
            current = single("sca")
            if current is None:
                add(root[0], node)
                continue
            if current.findtext("enabled","yes").strip() != "yes":
                raise ValueError("SCA disabled")
            policies = single("sca/policies")
            entry = node.find("policies/policy")
            if policies is None:
                add(current, node.find("policies"))
            else:
                found = [p for p in policies.findall("policy") if (p.text or "").strip() == entry.text]
                if not found:
                    add(policies, entry)
                elif len(found) > 1 or found[0].get("enabled", "yes") != "yes":
                    raise ValueError("Conflicting SCA policy")
        else:
            raise ValueError("Unexpected section")
    for pos, items in sorted(insertions.items(), reverse=True):
        content = b"\n" + b"\n".join(items) + b"\n"
        marker = b"<!-- " + hashlib.sha256(content).hexdigest().encode() + b" -->"
        base = base[:pos] + BEGIN + marker + content + END + base[pos:]
    parse(base)
    return base


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["apply", "check", "remove"])
    p.add_argument("config", type=pathlib.Path)
    p.add_argument("fragment", type=pathlib.Path)
    p.add_argument("candidate", type=pathlib.Path, nargs="?")
    args = p.parse_args()
    try:
        data = args.config.read_bytes()
        new = original(data) if args.action == "remove" else render(data, args.fragment.read_bytes())
        parse(new)
        if args.action == "check":
            if new != data:
                raise ValueError("Pending configuration changes")
        elif new != data:
            args.candidate.write_bytes(new)
            print("changed")
    except (OSError, ValueError, ET.ParseError, expat.ExpatError) as exc:
        # Never include XML, credentials or filenames from the agent in output.
        print(str(exc) if type(exc) is ValueError else "Cannot safely process agent configuration", file=sys.stderr)
        sys.exit(1)
