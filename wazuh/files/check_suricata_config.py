#!/usr/bin/env python3
"""Check only local EVE log collection without printing enrolled agent config."""
import pathlib
import re
import sys
import xml.etree.ElementTree as ET


def state(text, log_path):
    # Wazuh allows multiple ossec_config blocks; parse under a temporary wrapper.
    cleaned = re.sub(r"^\s*<\?xml[^?]*\?>", "", text, count=1)
    root = ET.fromstring("<document>" + cleaned + "</document>")
    blocks = root.findall("ossec_config")
    if not blocks:
        raise ValueError("No ossec_config block")
    matching = [item for block in blocks for item in block.findall("localfile")
                if item.findtext("location", "").strip() == log_path]
    if matching:
        if len(matching) != 1 or matching[0].findtext("log_format", "").strip() != "json":
            raise ValueError("Conflicting/duplicate localfile entry")
        return "present"
    if not re.search(r"^\s*</ossec_config>\s*$", text, re.MULTILINE):
        raise ValueError("Expected standalone closing ossec_config tag; review manually")
    return "absent"


if __name__ == "__main__":
    try:
        print(state(pathlib.Path(sys.argv[1]).read_text(), sys.argv[2]))
    except (OSError, ValueError, ET.ParseError):
        print("Cannot safely identify local EVE collection; review existing configuration.", file=sys.stderr)
        sys.exit(1)
