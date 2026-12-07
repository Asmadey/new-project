"""The button label and accent text of template/DESIGN.md must pass WCAG 4.5:1 in every theme, computed from the
file's own YAML tokens (white on the dark accent was 2.65:1). Run: python3 -m unittest tests/test_design_contrast.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import re, unittest
from pathlib import Path

TEXT = (Path(__file__).resolve().parent.parent / "template/DESIGN.md").read_text()


def tokens():
    head = TEXT.split("---\n")[1]
    out, mode = {}, None
    for line in head.splitlines():
        m = re.match(r"^  (light|dark|landing):", line)
        if m:
            mode = m.group(1); out[mode] = {}
        elif mode and (m := re.match(r'^    ([\w-]+): "(#[0-9A-Fa-f]{6})"', line)):
            out[mode][m.group(1)] = m.group(2)
        elif not line.startswith("    "):
            mode = mode if line.startswith("  ") else None
    return out


def lum(hex_):
    c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a, b):
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class AccentContrast(unittest.TestCase):
    def test_button_label_and_accent_text_pass_in_every_theme(self):
        for mode, c in tokens().items():
            page = c.get("background", c.get("bg"))
            self.assertIn("on-accent", c, mode)
            self.assertGreaterEqual(ratio(c["on-accent"], c["accent"]), 4.5, "%s: label on accent" % mode)
            self.assertGreaterEqual(ratio(c["accent"], page), 4.5, "%s: accent text on the page" % mode)

    def test_landing_hover_keeps_the_label_readable(self):
        hover = re.search(r"`--lp-accent`\s*\|\s*`#[0-9A-Fa-f]{6}` \(hover `(#[0-9A-Fa-f]{6})`\)", TEXT).group(1)
        self.assertGreaterEqual(ratio(tokens()["landing"]["on-accent"], hover), 4.5)

    def test_contract_is_filled_in_not_a_placeholder(self):
        body = TEXT.split("### Контракт контраста")[1].split("### Экраны и состояния")[0]
        self.assertNotIn("<итог", body)
        self.assertIn("on-accent", body)


if __name__ == "__main__":
    unittest.main()
