"""The README says .env.example explains every setting, so a new one must be added there too."""

import re

from twiggy.config import ROOT, Settings

LINES = (ROOT / ".env.example").read_text().splitlines()


def test_every_setting_is_listed():
    listed = {m[1].lower() for line in LINES if (m := re.match(r"#? ?([A-Z_]+)=", line))}
    assert set(Settings.model_fields) == listed


def test_optional_values_are_the_defaults():
    optional = {m[1].lower(): m[2] for line in LINES if (m := re.match(r"# ([A-Z_]+)=(.*)", line))}
    assert optional
    for name, value in optional.items():
        default = Settings.model_fields[name].default
        assert type(default)(value) == default, name
