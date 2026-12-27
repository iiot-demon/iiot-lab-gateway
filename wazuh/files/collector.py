"""Report a live local reader without parsing credentials or emitting log records."""
import os
from pathlib import Path
import sys


def collecting(proc, eve):
    for exe in proc.glob("[0-9]*/exe"):
        try:
            if os.readlink(exe) != "/var/ossec/bin/wazuh-logcollector":
                continue
            for fd in (exe.parent / "fd").iterdir():
                try:
                    if fd.samefile(eve):
                        return True
                except OSError:
                    continue
        except OSError:
            continue
    return False


if __name__ == "__main__":
    if not collecting(Path("/proc"), "/var/log/iiot-suricata/eve.json"):
        sys.exit("Wazuh logcollector has no open descriptor for the current EVE file.")
