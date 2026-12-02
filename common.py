"""Shared helpers: API client, Korean text normalization, bigram matching."""
import os
import re
import unicodedata

WORK = "/tmp/slt"


def client():
    import anthropic
    env = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.environ.get("ANTHROPIC_API_KEY") and os.path.exists(env):  # .env: ANTHROPIC_API_KEY=...
        for line in open(env):
            if line.startswith("ANTHROPIC_API_KEY="):
                os.environ["ANTHROPIC_API_KEY"] = line.split("=", 1)[1].strip().strip("'\"")
    return anthropic.Anthropic()


def norm(s):
    return re.sub(r"[^가-힣A-Za-z0-9]", "", unicodedata.normalize("NFC", s))


def bigrams(s):
    s = norm(s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def containment(seg, sent):
    """Share of the live segment's bigrams found in the manuscript sentence."""
    a, b = bigrams(seg), bigrams(sent)
    return len(a & b) / len(a) if a else 0.0
