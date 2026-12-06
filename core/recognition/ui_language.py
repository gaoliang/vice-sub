"""Localized diagnostics for the processes launched by the Mac app."""

import os


def text(english, chinese):
    return chinese if os.environ.get("VICESUB_UI_LANGUAGE") == "zh-Hans" else english
