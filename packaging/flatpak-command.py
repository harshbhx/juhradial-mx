#!/usr/bin/python3
"""Sandbox actions, with explicit opt-in host commands and visible failures.

Native host programs stay native. They are not rewritten into unrelated portal
actions. Without org.freedesktop.Flatpak they fail with a notification and the
saved command is left unchanged. With that permission, after a restart, they
run through flatpak-spawn --host.

The Screenshot portal actions are separate commands that invoke
portal_screenshot.py. Built-in Files commands use FileManager1.
"""
import html
import os
from pathlib import Path
import shlex
import subprocess
import sys

BASE = Path("/app/share/juhradial")
HOST_BINARIES = {
    "kwrite", "kcalc", "gnome-calculator", "qalculate-gtk", "xcalc",
    "gnome-text-editor", "gnome-characters", "plasma-emojier",
    "cosmic-edit", "ibus", "spectacle", "flameshot", "gnome-screenshot",
    "cosmic-screenshot",
}
CALCULATOR_PRESET = "kcalc || gnome-calculator || qalculate-gtk || xcalc"
EMOJI_HOST = "plasma-emojier || gnome-characters || ibus emoji"
VOLUME_KEYS = {
    "pactl set-sink-volume @DEFAULT_SINK@ +5%": 115,
    "pactl set-sink-volume @DEFAULT_SINK@ -5%": 114,
    "pactl set-sink-mute @DEFAULT_SINK@ toggle": 113,
}
FILES_COMMANDS = (["dolphin"], ["nautilus"], ["cosmic-files"], ["xdg-open", "~"])
HOST_DENIED = (
    "This saved host application cannot run because Flatpak host execution is disabled or unavailable. "
    "The action is unchanged. Enabling host execution is optional and not recommended: "
    "org.freedesktop.Flatpak allows arbitrary user-level commands and weakens the sandbox. "
    "Restart the Flatpak after changing it. "
    "Grant: flatpak override --user --talk-name=org.freedesktop.Flatpak org.juhlabs.JuhRadialMX. "
    "Revoke: flatpak override --user --no-talk-name=org.freedesktop.Flatpak org.juhlabs.JuhRadialMX."
)


def host_execution_available():
    """Probe the live host-command interface. An override file is not enough."""
    try:
        result = subprocess.run(
            ["flatpak-spawn", "--host", "true"],
            capture_output=True, timeout=3, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _portal_helper(args):
    return any(Path(arg).name in ("portal_screenshot.py", "portal_open_folder.py") for arg in args)


def _is_host_spawn(args):
    return bool(args) and Path(args[0]).name == "flatpak-spawn" and "--host" in args[1:]


def plan(command, shell=False):
    args = shlex.split(command)
    if not args:
        raise ValueError("Empty command")
    if len(args) > 1 and args[1].endswith("/bridge/host_applications.py"):
        raise ValueError(
            "This action was saved by the older host-access prototype. Reassign it to a supported action."
        )
    if _is_host_spawn(args):
        return args
    if _portal_helper(args):
        return args
    if command.strip() in VOLUME_KEYS:
        key = VOLUME_KEYS[command.strip()]
        return ["ydotool", "key", f"{key}:1", f"{key}:0"]
    if args == ["loginctl", "lock-session"]:
        return [
            "gdbus", "call", "--session", "--dest", "org.freedesktop.ScreenSaver",
            "--object-path", "/ScreenSaver", "--method", "org.freedesktop.ScreenSaver.Lock",
        ]
    if args in FILES_COMMANDS:
        return [sys.executable, str(BASE / "portal_open_folder.py")]
    if command.strip() == CALCULATOR_PRESET or args[0] in HOST_BINARIES:
        if not host_execution_available():
            raise ValueError(HOST_DENIED)
        if shell or command.strip() == CALCULATOR_PRESET:
            return ["flatpak-spawn", "--host", "sh", "-c", command]
        return ["flatpak-spawn", "--host", *args]
    return ["sh", "-c", command] if shell else args


def plan_emoji():
    if host_execution_available():
        return ["flatpak-spawn", "--host", "sh", "-c", EMOJI_HOST]
    raise ValueError(
        "The desktop emoji application needs Flatpak host execution, which is disabled. "
        + HOST_DENIED
    )


def require_host_access(command):
    """Saved picker actions must not disappear into a discarded stderr stream."""
    args = shlex.split(command)
    if not _is_host_spawn(args):
        return
    if host_execution_available():
        return
    raise ValueError(HOST_DENIED)


def notify_error(message):
    """Tell the user why a saved action did not run."""
    print("Desktop action failed: " + message, file=sys.stderr)
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(
            "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify",
            GLib.Variant("(susssasa{sv}i)", (
                "JuhRadial MX", 0, "org.juhlabs.JuhRadialMX",
                "Application action could not run", html.escape(message), [],
                {"desktop-entry": GLib.Variant("s", "org.juhlabs.JuhRadialMX")}, -1)),
            GLib.VariantType.new("(u)"),
            Gio.DBusCallFlags.NONE, 3000, None)
    except Exception as error:
        print("Could not display action notification: " + str(error), file=sys.stderr)
        subprocess.run(["notify-send", "JuhRadial MX", message], check=False, timeout=3)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--emoji"]:
        planned = plan_emoji()
        os.execvp(planned[0], planned)
    if len(argv) != 2 or argv[0] not in ("--exec", "--shell"):
        raise ValueError("Expected --exec COMMAND or --shell COMMAND")
    require_host_access(argv[1])
    planned = plan(argv[1], shell=argv[0] == "--shell")
    os.execvp(planned[0], planned)


def run(argv=None):
    try:
        main(argv)
        return 0
    except (OSError, ValueError) as error:
        notify_error(str(error))
        return 1


if __name__ == "__main__":
    sys.exit(run())
