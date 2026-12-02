"""Flatpak action routing keeps a closed sandbox unless host execution is live."""
import importlib.util
from pathlib import Path
import shlex
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("commands", ROOT / "packaging/flatpak-command.py")
commands = importlib.util.module_from_spec(spec)
spec.loader.exec_module(commands)


class CommandsTest(unittest.TestCase):
    def test_command_stays_local(self):
        self.assertEqual(commands.plan("example 'two words'"), ["example", "two words"])
        self.assertEqual(commands.plan("echo one | cat", True), ["sh", "-c", "echo one | cat"])

    def test_manifest_never_grants_host_execution(self):
        text = (ROOT / "packaging/org.juhlabs.JuhRadialMX.yaml").read_text()
        self.assertNotIn("--talk-name=org.freedesktop.Flatpak", text)
        self.assertNotIn("--socket=session-bus", text)
        self.assertNotIn("--filesystem=host", text)
        self.assertIn("--talk-name=org.freedesktop.FileManager1", text)

    def test_files_use_file_manager_and_portals_stay_inside(self):
        with patch.object(commands, "host_execution_available", return_value=False):
            files = commands.plan("dolphin")
            self.assertTrue(files[-1].endswith("/portal_open_folder.py"))
            portal = commands.plan("python3 /app/share/juhradial/portal_screenshot.py --output clipboard")
        self.assertEqual(portal[0], "python3")
        self.assertIn("--output", portal)
        self.assertNotIn("flatpak-spawn", portal)

    def test_native_screenshot_is_not_replaced_by_the_portal(self):
        with patch.object(commands, "host_execution_available", return_value=False):
            with self.assertRaises(ValueError) as caught:
                commands.plan("spectacle")
        self.assertIn("disabled or unavailable", str(caught.exception))
        self.assertIn("weakens the sandbox", str(caught.exception))
        self.assertNotIn("flatpak override", str(caught.exception))
        with patch.object(commands, "host_execution_available", return_value=True):
            self.assertEqual(commands.plan("spectacle --region"),
                             ["flatpak-spawn", "--host", "spectacle", "--region"])

    def test_host_apps_need_live_permission(self):
        for command in ["kwrite", "kcalc", commands.CALCULATOR_PRESET]:
            with patch.object(commands, "host_execution_available", return_value=False):
                with self.assertRaises(ValueError):
                    commands.plan(command, True)
            with patch.object(commands, "host_execution_available", return_value=True):
                argv = commands.plan(command, command != "kwrite")
                self.assertEqual(argv[:3], ["flatpak-spawn", "--host", "sh"] if command != "kwrite"
                                 else ["flatpak-spawn", "--host", "kwrite"])

    def test_old_host_picker_actions_rejected(self):
        with self.assertRaises(ValueError):
            commands.plan("python3 /app/share/juhradial/settings-qt/bridge/host_applications.py launch org.example.App.desktop")

    def test_saved_host_launch_is_kept_and_notified_when_revoked(self):
        argv = ["flatpak-spawn", "--host", "gio", "launch", "/host/app name.desktop"]
        self.assertEqual(commands.plan(shlex.join(argv)), argv)
        with patch.object(commands, "host_execution_available", return_value=False), \
                patch.object(commands, "notify_error") as notify, \
                patch.object(commands.os, "execvp") as execute:
            self.assertEqual(commands.run(["--exec", shlex.join(argv)]), 1)
        execute.assert_not_called()
        self.assertIn("disabled or unavailable", notify.call_args.args[0])
        with patch.object(commands, "host_execution_available", return_value=True), \
                patch.object(commands, "notify_error") as notify, \
                patch.object(commands.os, "execvp") as execute:
            self.assertEqual(commands.run(["--exec", shlex.join(argv)]), 0)
        execute.assert_called_once_with(argv[0], argv)
        notify.assert_not_called()

    def test_sandbox_action_does_not_probe_host_access(self):
        with patch.object(commands, "host_execution_available") as probe:
            commands.require_host_access("playerctl play-pause")
            self.assertIn("org.freedesktop.ScreenSaver.Lock", commands.plan("loginctl lock-session"))
        probe.assert_not_called()

    def test_volume_uses_private_input(self):
        self.assertEqual(
            commands.plan("pactl set-sink-mute @DEFAULT_SINK@ toggle"),
            ["ydotool", "key", "113:1", "113:0"],
        )

    def test_host_gui_receives_the_session_display(self):
        with patch.object(commands, "host_session_env_args", return_value=[
            "--env=WAYLAND_DISPLAY=wayland-1",
            "--env=DISPLAY=:0",
        ]):
            argv = commands.apply_host_session(["flatpak-spawn", "--host", "spectacle"])
            again = commands.apply_host_session(argv)
        self.assertEqual(argv, [
            "flatpak-spawn", "--host",
            "--env=WAYLAND_DISPLAY=wayland-1",
            "--env=DISPLAY=:0",
            "spectacle",
        ])
        self.assertEqual(again, argv)
        self.assertEqual(commands.apply_host_session(["sh", "-c", "true"]), ["sh", "-c", "true"])

    def test_host_session_env_keeps_display_variables_only(self):
        sample = "WAYLAND_DISPLAY=wayland-1\nDISPLAY=:0\nXDG_CURRENT_DESKTOP=KDE\nSECRET=token\n"
        completed = subprocess.CompletedProcess([], 0, stdout=sample, stderr="")
        with patch.object(commands.subprocess, "run", return_value=completed):
            args = commands.host_session_env_args()
        self.assertEqual(args, [
            "--env=WAYLAND_DISPLAY=wayland-1",
            "--env=DISPLAY=:0",
            "--env=XDG_CURRENT_DESKTOP=KDE",
        ])

    def test_host_denial_notification_has_a_docs_button(self):
        request = commands.notification_request(commands.HOST_DENIED)
        self.assertEqual(
            request["actions"],
            [commands.HOST_DOCS_ACTION, commands.HOST_DOCS_LABEL],
        )
        self.assertEqual(request["url"], commands.HOST_DOCS_URL)
        self.assertIn("optional-host-commands-not-recommended", request["url"])
        self.assertIn(f'<a href="{commands.HOST_DOCS_URL}">', request["body"])
        self.assertEqual(request["timeout"], 30000)
        self.assertNotIn("flatpak override", request["body"])
        plain = commands.notification_request("The program could not start")
        self.assertEqual(plain["actions"], [])
        self.assertEqual(plain["url"], "")

    def test_emoji_uses_host_only_when_permitted(self):
        with patch.object(commands, "host_execution_available", return_value=False):
            with self.assertRaises(ValueError):
                commands.plan_emoji()
        with patch.object(commands, "host_execution_available", return_value=True):
            self.assertEqual(commands.plan_emoji()[:3], ["flatpak-spawn", "--host", "sh"])


class HostPickerTest(unittest.TestCase):
    def test_probe_fails_closed_and_lists_only_after_permission(self):
        import sys
        sys.path.insert(0, str(ROOT / "settings-qt"))
        from bridge import host_applications as host
        from bridge import host_applications_probe as probe
        with patch.object(host.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            self.assertFalse(host.host_access_allowed())
        with patch.object(host.subprocess, "run", side_effect=FileNotFoundError):
            self.assertFalse(host.host_access_allowed())
        with patch.object(probe.shutil, "which", side_effect=lambda cmd: "/usr/bin/gio" if cmd == "gio" else None):
            rows = probe.applications([])
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
