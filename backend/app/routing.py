"""Decide whether a question is about NOW or about the PAST.

"What's in front of me?" has no meaning to match against stored frames: CLIP similarity between
that sentence and any frame is low, so it would fall under SEARCH_MIN_SCORE and always give
"I'm not sure". Such questions are answered from the newest frames instead (time filter).
"What was written on the door I just passed?" is a memory question and uses hybrid search.
"""
import re

_AR = r"[ء-ي]"  # Arabic letter, used to fake word boundaries (\b does not work well)


def _ar(words: str) -> str:
    # optional و / ف prefix ("وأمامي"), no other Arabic letter around the word
    return rf"(?<!{_AR})[وف]?(?:{words})(?!{_AR})"


_NOW = re.compile(
    "|".join([
        # English
        r"\b(in front of me|ahead of me|right now|at the moment|around me|where am i)\b",
        # "what can you see", "can you see a chair", "what objects you can see", "do you see"
        r"\b(can|do) you see\b",
        r"\byou can see\b",
        r"\bwhat('s| is) (here|there|around)\b",
        r"^\W*(is|are) there\b",  # "Is there a chair?" (not "Where is there…" or "was there")
        r"\bwhat am i (looking at|holding|facing|pointing at)\b",
        r"\bwhat('s| is) (this|that)\b",
        r"\bdescribe (the |this )?(scene|room|place|view|this)\b",
        # Arabic (MSA + Levantine)
        _ar(r"[أا]مامي|[أا]مامك|قدامي|قدامك|الآن|الان|هلق|حاليا|حاليًا|حولي|هذا|هذه|هيدا|هيدي"),
        _ar(r"ترى|بتشوف|شايف"),
        # French
        r"\b(devant moi|maintenant|en ce moment|autour de moi|où suis-je)\b",
        r"\bqu'est-ce que (c'est|tu vois)\b",
        r"\b(que vois-tu|tu vois|vois-tu)\b",
    ]),
    re.IGNORECASE,
)

# Chatter around the real question ("Hello, how are you? What can you see?"). It dilutes the
# CLIP match, so it is dropped from the search text. Whole sentences only, never single words.
_FILLER_WORD = (
    r"(?:hello|hi|hey|okay|ok|so|um+|uh+|thanks?|thank you|please|test(?:ing)?|there|nazra"
    r"|how are you(?: doing)?|blah"
    r"|مرحبا|مرحباً|السلام عليكم|كيفك|كيف حالك|شكرا|شكرًا"
    r"|bonjour|salut|ça va|merci)"
)
# a sentence made only of filler phrases, e.g. "Hello, how are you?" or "Blah blah blah"
_FILLER = re.compile(rf"^\W*(?:{_FILLER_WORD}(?!\w)\W*)+$", re.IGNORECASE)
_SENTENCE = re.compile(r"[^.?!؟]+[.?!؟]*")


def search_query(text: str) -> str:
    """The text sent to /search: filler sentences removed, repeated sentences once."""
    kept, seen = [], set()
    for s in (m.group().strip() for m in _SENTENCE.finditer(text or "")):
        key = re.sub(r"\W+", " ", s).strip().lower()
        if not key or _FILLER.match(s) or key in seen:
            continue
        seen.add(key)
        kept.append(s)
    return " ".join(kept) or (text or "").strip()

_PAST = re.compile(
    "|".join([
        r"\b(passed|earlier|before|ago|previous(ly)?|last time|was|were|saw|seen|did)\b",
        _ar(r"مررت|مرقت|مرّيت|مريت|قبل|سابقا|سابقًا|كان|كانت|رأيت|شفت|مرينا"),
        r"\b(passé|passée|avant|tout à l'heure|il y a|était|étaient|vu|précédent)\b",
    ]),
    re.IGNORECASE,
)


def is_about_now(*texts: str) -> bool:
    """True if any text asks about the present and none points to the past.

    Pass the original transcript and its English translation: either may carry the cue.
    """
    texts = [t for t in texts if t]
    return any(_NOW.search(t) for t in texts) and not any(_PAST.search(t) for t in texts)
