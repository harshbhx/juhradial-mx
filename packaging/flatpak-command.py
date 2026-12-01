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
HOST_DOCS_URL = (
    "https://github.com/zany130/juhradial-mx/blob/integration/all-packages/"
    "packaging/FLATPAK.md#optional-host-commands-not-recommended"
)
HOST_DOCS_ACTION = "host-commands"
HOST_DOCS_LABEL = "Host commands and security"
HOST_DENIED = (
    "This action cannot run because Flatpak host execution is disabled or unavailable. "
    "The saved action is unchanged. Enabling it is optional and not recommended: "
    "org.freedesktop.Flatpak lets this application run arbitrary commands as your user "
    "and weakens the sandbox. Host commands and security explains why it is off."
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


# flatpak-spawn --host drops the graphical session. Spectacle then aborts
# before it can open. These are the only variables copied back in.
HOST_SESSION_KEYS = (
    "WAYLAND_DISPLAY",
    "DISPLAY",
    "XDG_CURRENT_DESKTOP",
    "XDG_SESSION_TYPE",
    "XDG_SESSION_DESKTOP",
    "QT_QPA_PLATFORM",
    "GDK_BACKEND",
)


def host_session_env_args():
    """Read the user session display from systemd, not from this sandbox."""
    try:
        result = subprocess.run(
            ["flatpak-spawn", "--host", "systemctl", "--user", "show-environment"],
            capture_output=True, text=True, timeout=3, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    found = {}
    for line in result.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in HOST_SESSION_KEYS and value:
            found[key] = value
    return [f"--env={key}={found[key]}" for key in HOST_SESSION_KEYS if key in found]


def apply_host_session(argv):
    """Give a host command the session display flatpak-spawn removed."""
    if not _is_host_spawn(argv):
        return list(argv)
    if any(arg.startswith("--env=WAYLAND_DISPLAY=") or arg.startswith("--env=DISPLAY=") for arg in argv):
        return list(argv)
    extra = host_session_env_args()
    if not extra:
        return list(argv)
    host_index = argv.index("--host")
    return [*argv[:host_index + 1], *extra, *argv[host_index + 1:]]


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
    raise ValueError(HOST_DENIED)


def require_host_access(command):
    """Saved picker actions must not disappear into a discarded stderr stream."""
    args = shlex.split(command)
    if not _is_host_spawn(args):
        return
    if host_execution_available():
        return
    raise ValueError(HOST_DENIED)


def offers_host_docs(message):
    return message == HOST_DENIED or message.endswith(HOST_DENIED)


def notification_request(message):
    """Desktop notification for a failed action. Host denial adds a docs button."""
    docs = offers_host_docs(message)
    body = html.escape(message)
    if docs:
        body += '<br/><a href="%s">%s</a>' % (
            html.escape(HOST_DOCS_URL, quote=True), html.escape(HOST_DOCS_LABEL))
    return {
        "summary": "Application action could not run",
        "body": body,
        "actions": [HOST_DOCS_ACTION, HOST_DOCS_LABEL] if docs else [],
        "url": HOST_DOCS_URL if docs else "",
        "timeout": 30000 if docs else -1,
    }


def open_host_docs(url):
    try:
        from gi.repository import Gio
        Gio.AppInfo.launch_default_for_uri(url, None)
        return
    except Exception as error:
        print("Could not open host-command documentation: " + str(error), file=sys.stderr)
    subprocess.run(["xdg-open", url], check=False, timeout=5)


def _notification_variant(request, glib):
    return glib.Variant("(susssasa{sv}i)", (
        "JuhRadial MX", 0, "org.juhlabs.JuhRadialMX",
        request["summary"], request["body"], request["actions"],
        {"desktop-entry": glib.Variant("s", "org.juhlabs.JuhRadialMX")},
        request["timeout"],
    ))


def _variant_payload(params):
    for arg in reversed(params):
        unpack = getattr(arg, "unpack", None)
        if unpack is not None:
            return unpack()
    return ()


def _wait_for_docs_action(bus, glib, note_id, url, timeout_ms):
    """Stay on the bus until the button is used or the notification closes."""
    from gi.repository import Gio
    loop = glib.MainLoop()

    def finish():
        if loop.is_running():
            loop.quit()
        return False

    def on_action(*params):
        nid, key = _variant_payload(params)
        if nid != note_id:
            return
        if key == HOST_DOCS_ACTION:
            open_host_docs(url)
        finish()

    def on_closed(*params):
        nid, _reason = _variant_payload(params)
        if nid == note_id:
            finish()

    bus.signal_subscribe(
        None, "org.freedesktop.Notifications", "ActionInvoked",
        "/org/freedesktop/Notifications", None, Gio.DBusSignalFlags.NONE, on_action)
    bus.signal_subscribe(
        None, "org.freedesktop.Notifications", "NotificationClosed",
        "/org/freedesktop/Notifications", None, Gio.DBusSignalFlags.NONE, on_closed)
    wait_ms = timeout_ms if timeout_ms and timeout_ms > 0 else 30000
    glib.timeout_add(wait_ms + 2000, finish)
    loop.run()


def _notify_gio(request):
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        result = bus.call_sync(
            "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify",
            _notification_variant(request, GLib),
            GLib.VariantType.new("(u)"),
            Gio.DBusCallFlags.NONE, 3000, None)
    except Exception as error:
        print("Could not display action notification: " + str(error), file=sys.stderr)
        return False
    if request["url"]:
        _wait_for_docs_action(bus, GLib, int(result.unpack()[0]), request["url"], request["timeout"])
    return True


def _notify_send(request):
    argv = ["notify-send", "--app-name=JuhRadial MX", "--icon=org.juhlabs.JuhRadialMX"]
    if request["url"]:
        argv += [
            "--wait", "--expire-time", "30000",
            "--action", f"{HOST_DOCS_ACTION}={HOST_DOCS_LABEL}",
        ]
    argv += [request["summary"], request["body"]]
    try:
        result = subprocess.run(
            argv, capture_output=True, text=True,
            timeout=40 if request["url"] else 3, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        print("Could not display action notification: " + str(error), file=sys.stderr)
        return
    if request["url"] and HOST_DOCS_ACTION in (result.stdout or ""):
        open_host_docs(request["url"])


def notify_error(message):
    """Tell the user why a saved action did not run."""
    print("Desktop action failed: " + message, file=sys.stderr)
    request = notification_request(message)
    if request["url"]:
        print("Host commands and security: " + request["url"], file=sys.stderr)
    if _notify_gio(request):
        return
    _notify_send(request)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--emoji"]:
        planned = apply_host_session(plan_emoji())
        os.execvp(planned[0], planned)
    if len(argv) != 2 or argv[0] not in ("--exec", "--shell"):
        raise ValueError("Expected --exec COMMAND or --shell COMMAND")
    require_host_access(argv[1])
    planned = apply_host_session(plan(argv[1], shell=argv[0] == "--shell"))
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
