# Einsatzalarm für BlaulichtSMS. © 2026 Stefan Regenfelder
"""Einsatzart aus dem Alarmtext. Im Zweifel 'Sonstiger Einsatz', nie verschlucken."""
import re

from .config import KIND_DRILL, KIND_FIRE, KIND_HAZMAT, KIND_OTHER, KIND_TECH


def _fold(text):
    text = str(text).casefold()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue")):
        text = text.replace(a, b)
    return text


def _find(word, text):
    """Kurze Wörter und Kürzel (B3, Gas) nur als ganzes Wort, sonst träfe 'Gas' auch 'Gasse'."""
    word = _fold(word)
    if len(word) <= 3:
        match = re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text)
        return match.start() if match else -1
    return text.find(word)


def classify(text, kinds):
    """Gibt (Einsatzart, gefundenes Stichwort) zurück."""
    folded = _fold(text)
    start = folded.lstrip(" \t\r\n*#-!:.\"'([")
    # Ein Probealarm wird normalerweise nicht gemeldet. Darum nur als ganzes Wort am Textanfang.
    for word in kinds[str(KIND_DRILL)]["words"]:
        if re.match(re.escape(_fold(word)) + r"(?!\w)", start):
            return KIND_DRILL, word
    hits = []
    for kind in (KIND_FIRE, KIND_TECH, KIND_HAZMAT):
        for word in kinds[str(kind)]["words"]:
            position = _find(word, folded)
            if position >= 0:
                is_code = bool(re.fullmatch(r"[A-Za-z]{1,2}[ -]?\d{1,2}", word))
                hits.append((0 if is_code else 1, position, -len(word), kind, word))
    if hits:
        best = min(hits)
        return best[3], best[4]
    return KIND_OTHER, ""
