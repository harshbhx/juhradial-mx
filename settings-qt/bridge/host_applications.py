"""Explicit opt-in Flatpak host picker. No permission changes or shell execution."""
import json
from pathlib import Path
import subprocess


def host_access_allowed():
    """Probe the actual host-command interface, not a cached UI preference."""
    try:
        return subprocess.run(
            ["flatpak-spawn", "--host", "true"],
            capture_output=True, timeout=3, check=False,
        ).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def list_host_applications():
    source = Path(__file__).with_name("host_applications_probe.py").read_text()
    result = subprocess.run(
        ["flatpak-spawn", "--host", "python3", "-c", source],
        capture_output=True, text=True, timeout=8, check=False,
    )
    if result.returncode:
        raise RuntimeError(
            "Host application discovery failed. The host needs Python 3 and gio; "
            "check host-command permission and restart the Flatpak after granting it."
        )
    rows = json.loads(result.stdout)
    if not isinstance(rows, list):
        raise ValueError("Invalid host application list")
    return rows
