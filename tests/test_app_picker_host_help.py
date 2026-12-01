"""The Flatpak picker links to the host-command docs instead of embedding them."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PICKER = ROOT / "settings-qt/qml/components/AppPicker.qml"
DOCS = ROOT / "packaging/FLATPAK.md"
URL = (
    "https://github.com/zany130/juhradial-mx/blob/integration/all-packages/"
    "packaging/FLATPAK.md#optional-host-commands-not-recommended"
)


class AppPickerHostHelpTest(unittest.TestCase):
    def test_unavailable_state_links_to_the_docs(self):
        text = PICKER.read_text(encoding="utf-8")
        self.assertIn("Host application picking unavailable", text)
        self.assertIn("Granting flatpak-spawn host access enables this picker", text)
        self.assertIn('qsTr("Host commands and security")', text)
        self.assertEqual(text.count(URL), 2)
        self.assertNotIn("flatpak override", text)
        self.assertNotIn("--talk-name=org.freedesktop.Flatpak", text)

    def test_docs_keep_the_grant_and_revoke_commands(self):
        docs = DOCS.read_text(encoding="utf-8")
        self.assertIn("## Optional host commands (not recommended)", docs)
        self.assertIn("--talk-name=org.freedesktop.Flatpak", docs)
        self.assertIn("--no-talk-name=org.freedesktop.Flatpak", docs)
        self.assertIn("Do not enable this", docs)
        self.assertIn("any command as your user", docs)
        self.assertIn("weakens the sandbox", docs)
        self.assertIn("not recommended", docs)
        self.assertIn("Restart", docs)
