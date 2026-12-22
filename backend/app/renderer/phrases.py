"""Show an ayah a few words at a time, in step with the reciter.

Timing comes only from the recording's own official word timestamps (see
services/surah_audio.py), never from a guess: an ayah whose timestamps are
missing, or do not match its words one to one, stays on screen whole.

The words are never changed, reordered or dropped. Joining an ayah's phrases
with spaces gives back the exact text of the ayah, pause signs included.
"""
from __future__ import annotations

from dataclasses import dataclass

# Uthmani pause signs written as tokens of their own between two words.
MARKS = set("\u06d6\u06d7\u06d8\u06d9\u06da\u06db\u06dc\u06de\u06e9")
# Signs that do not invite a stop: ۙ (do not stop) and ۛ (stop at one of the two).
NO_STOP = set("\u06d9\u06db")
MAX_WORDS = 5
MIN_SECONDS = 0.9     # a phrase shown for less than this joins its neighbour
JOINED_MAX = 7        # ... unless that would make it longer than this
WHOLE_AYAH_SCALE = 0.62

_DROP = {chr(c) for c in [*range(0x0610, 0x061B), *range(0x064B, 0x0660), 0x0670, 0x0640,
                          *range(0x06D6, 0x06EE)]}
# Words that lean on what follows, so a phrase should not end on one.
_LEANS = {"من", "في", "فى", "علي", "على", "الي", "إلى", "إلي", "عن", "ان", "أن", "إن", "الذين", "الذي", "الذى",
          "التي", "التى", "ثم", "او", "أو", "اذا", "إذا", "كل", "بين", "يوم", "رب", "حتى", "حتي", "قد", "هو",
          "مع", "ذو", "ذا", "ذي", "ذى", "يا", "كان", "كانوا", "بعد", "قبل", "عند", "غير", "بغير", "قال", "قل", "إذ", "اذ"}
# Short words that belong to the word before them (سَأَلَكَ عِبَادِى عَنِّى).
_CLINGS = {"به", "بها", "بهم", "بى", "بي", "لى", "لي", "له", "لها", "لهم", "لكم", "لك", "لنا", "عنى", "عني", "عنه",
           "عنها", "عنهم", "عليه", "عليها", "عليهم", "عليكم", "إليه", "إليها", "إليهم", "إليك", "فيه", "فيها",
           "فيهم", "منه", "منها", "منهم", "منكم"}
_THEN = tuple("ف\u064e" + ch for ch in "\u0671إألتينهقس")  # فَـ = "so / then", opening a clause
# Cutting right after one of these, or next to إلا, could show the opposite of the meaning.
_NEGATIONS = {"لا", "ألا", "لم", "لن", "ما", "ليس", "ليست", "إله", "اله", "إن", "لئن"}


def bare(word: str) -> str:
    """A word without harakat and small signs, with plain alefs, for look-ups only."""
    out = "".join(ch for ch in word if ch not in _DROP)
    return out.replace("\u0671", "ا").replace("آ", "ا").strip()


def _core(word: str) -> str:
    """bare() without a leading و or ف."""
    w = bare(word)
    return w[1:] if len(w) > 2 and w[0] in "وف" else w


_EXCEPT = {"إلا", "الا"}


def misleading_cut(words: list[str], i: int) -> bool:
    """True if a cut before words[i] could mislead: لا | إله, لا إله | إلا هو, لا إله إلا | هو."""
    before, after = _core(words[i - 1]), _core(words[i])
    return after in _EXCEPT or before in _EXCEPT or before in _NEGATIONS


def _cut_cost(words: list[str], i: int) -> float:
    """How much a cut before words[i] hurts the reading; negative = a natural place."""
    before, after, raw = _core(words[i - 1]), bare(words[i]), words[i]
    earlier = _core(words[i - 2]) if i > 1 else ""
    if earlier in _EXCEPT and before in {"هو", "الله", "أنت", "انت"}:
        return -4                                      # after a whole لا إله إلا هو
    cost = 0.0
    if before in _LEANS or bare(words[i - 1]) in _LEANS:
        cost += 8
    if earlier in _NEGATIONS:                          # لا تقربوا | الصلوة
        cost += 5
    if after in {"الله", "لله", "ربك", "ربهم", "ربي", "ربى"}:  # usually completes the word before it
        cost += 6
    if after == "وأنتم":                               # a condition on what came just before
        cost += 6
    elif after[:3] == "وال" and after != "والله":      # السموت والأرض
        cost += 5
    elif after[:1] == "و" and len(after) > 2:          # a new clause
        cost -= 2
    elif raw.startswith(_THEN) and len(after) > 3:
        cost -= 2
    if after in _CLINGS:
        cost += 5
    if before == "ءامنوا" and earlier in {"الذين"}:    # after the call يأيها الذين ءامنوا
        cost -= 3
    # A bare noun before a genitive ٱلـ noun is usually one unit (خَلْقِ ٱلسَّمَٰوَٰتِ).
    if raw.startswith("\u0671ل") and raw.rstrip().endswith("\u0650") and not before.startswith("ال"):
        cost += 4
    return cost


@dataclass
class Phrase:
    first: int  # word numbers, counted from 1 as in the timestamps
    last: int
    text: str


def words_of(text: str) -> list[tuple[str, str]]:
    """[(word, pause sign after it or "")]"""
    out: list[tuple[str, str]] = []
    lead = ""  # ۞ stands before the first word and is not a word itself
    for tok in text.split():
        if all(ch in MARKS for ch in tok):
            if out:
                out[-1] = (out[-1][0], (out[-1][1] + " " + tok).strip())
            else:
                lead += tok + " "
        else:
            out.append((lead + tok, ""))
            lead = ""
    return out


def _split_run(words: list[str], max_words: int) -> list[int]:
    """Sizes of the pieces a run of words is cut into (lowest total cost)."""
    n = len(words)
    if n <= max_words:
        return [n]
    ideal = n / max(1, round(n / (max_words - 1)))
    best: list[tuple[float, list[int]] | None] = [None] * (n + 1)
    best[0] = (0.0, [])
    for end in range(1, n + 1):
        # A longer piece is allowed, at a price, when every shorter cut is a bad one.
        for size in range(1, min(end, max_words + 3) + 1):
            prev = best[end - size]
            if prev is None or (end < n and misleading_cut(words, end)):
                continue
            cost = prev[0] + (size - ideal) ** 2 + 6 * max(0, size - max_words)
            if size == 1:
                cost += 10
            if end < n:
                cost += _cut_cost(words, end)
            if best[end] is None or cost < best[end][0]:
                best[end] = (cost, prev[1] + [size])
    return best[n][1] if best[n] else [n]


def split(text: str, max_words: int = MAX_WORDS) -> list[Phrase]:
    """Cut an ayah at its pause signs first, then long runs at the least harmful places."""
    toks = words_of(text)
    if not toks:
        return []
    runs: list[list[int]] = [[]]
    for i, (_, mark) in enumerate(toks):
        runs[-1].append(i)
        if mark and not set(mark) & NO_STOP and i + 1 < len(toks):
            runs.append([])
    # A lone word between two pause signs reads better with its neighbour.
    i = 0
    while i < len(runs) and len(runs) > 1:
        if len(runs[i]) == 1:
            j = i + 1 if i + 1 < len(runs) and (i == 0 or len(runs[i + 1]) <= len(runs[i - 1])) else i - 1
            if len(runs[i]) + len(runs[j]) <= max_words:
                a, b = min(i, j), max(i, j)
                runs[a:b + 1] = [runs[a] + runs[b]]
                i = 0
                continue
        i += 1
    out: list[Phrase] = []
    for run in runs:
        at = 0
        for size in _split_run([toks[k][0] for k in run], max_words):
            idx = run[at:at + size]
            at += size
            out.append(Phrase(idx[0] + 1, idx[-1] + 1,
                              " ".join(f"{toks[k][0]} {toks[k][1]}".strip() for k in idx)))
    return out


def _merge(a: Phrase, b: Phrase) -> Phrase:
    return Phrase(a.first, b.last, f"{a.text} {b.text}")


def timed(text: str, words: list, start: float, end: float, offset: float,
          max_words: int = MAX_WORDS) -> list[tuple[Phrase, float, float]] | None:
    """[(phrase, start_s, end_s)] covering start..end with no gap, or None to show the ayah whole.

    words = the recording's [word number, start ms, end ms] list for this ayah;
    offset = where the video's zero sits in that recording, in seconds. A reciter who goes
    back and repeats words gets the phrase he repeats shown again.
    """
    try:
        marks = sorted((int(float(w[1])), int(w[0])) for w in words or [])
    except (TypeError, ValueError, IndexError):
        return None
    count = len(words_of(text))
    if not marks or {n for _, n in marks} != set(range(1, count + 1)):
        return None
    phrases = split(text, max_words)
    while len(phrases) > 1:
        events: list[list] = []
        for ms, n in marks:
            k = next(i for i, p in enumerate(phrases) if p.first <= n <= p.last)
            if not events or events[-1][0] != k:
                events.append([k, ms / 1000.0 - offset])
        events[0][1] = start
        ends = [e[1] for e in events[1:]] + [end]
        if any(b <= a for (_, a), b in zip(events, ends)):
            return None  # timestamps outside this ayah's own span
        short = [(b - a, k) for (k, a), b in zip(events, ends) if b - a < MIN_SECONDS]
        for _, k in sorted(short):
            sizes = [(phrases[j].last - phrases[j].first + 1, j) for j in (k - 1, k + 1) if 0 <= j < len(phrases)]
            size, j = min(sizes)
            if size + phrases[k].last - phrases[k].first + 1 <= JOINED_MAX:
                a, b = min(j, k), max(j, k)
                phrases[a:b + 1] = [_merge(phrases[a], phrases[b])]
                break
        else:
            return [(phrases[k], a, b) for (k, a), b in zip(events, ends)]
    return None
