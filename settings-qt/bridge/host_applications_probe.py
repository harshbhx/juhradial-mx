"""Read host desktop entries using only Python's standard library.

Sent to the host interpreter through flatpak-spawn after explicit permission.
Launching delegates Desktop Entry Exec field codes to host gio.
"""
import configparser
import json
import locale
import os
from pathlib import Path
import shlex
import shutil


def applications(roots=None):
    if not shutil.which("gio"):
        raise RuntimeError("Host gio is required to launch desktop entries")
    if roots is None:
        data = os.environ.get("XDG_DATA_HOME", "")
        data = Path(data) if data and Path(data).is_absolute() else Path.home() / ".local/share"
        roots = [data]
        roots.extend(
            Path(entry) for entry in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
            if entry and Path(entry).is_absolute()
        )
        roots += [data / "flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    desktops = set(filter(None, os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")))
    language = (locale.getlocale()[0] or "").split(".")[0]
    seen, rows = set(), []
    for root in dict.fromkeys(roots):
        directory = root / "applications"
        for path in sorted(directory.rglob("*.desktop")):
            app_id = str(path.relative_to(directory)).replace("/", "-")
            if app_id in seen:
                continue
            seen.add(app_id)
            try:
                parser = configparser.ConfigParser(interpolation=None, strict=False)
                parser.optionxform = str
                parser.read(path, encoding="utf-8")
                entry = parser["Desktop Entry"]
                if entry.get("Type") != "Application" or any(
                    entry.getboolean(key, fallback=False) for key in ("Hidden", "NoDisplay", "Terminal")
                ):
                    continue
                only = set(filter(None, entry.get("OnlyShowIn", "").split(";")))
                excluded = set(filter(None, entry.get("NotShowIn", "").split(";")))
                if (only and not desktops.intersection(only)) or desktops.intersection(excluded):
                    continue
                if entry.get("TryExec") and not shutil.which(entry["TryExec"]):
                    continue
                if not entry.get("Exec") and not entry.getboolean("DBusActivatable", fallback=False):
                    continue
                name = (
                    entry.get(f"Name[{language}]")
                    or entry.get(f"Name[{language.split('_')[0]}]")
                    or entry.get("Name")
                )
                if not name:
                    continue
                icon = entry.get("Icon", "")
                if "/" in icon:
                    icon = ""
                rows.append(dict(
                    id=app_id, name=name, description=entry.get("Comment", ""),
                    icon=icon,
                    command=shlex.join(["flatpak-spawn", "--host", "gio", "launch", str(path)]),
                ))
            except (OSError, ValueError, KeyError, configparser.Error):
                continue
    return sorted(rows, key=lambda row: row["name"].casefold())


if __name__ == "__main__":
    print(json.dumps(applications()))
