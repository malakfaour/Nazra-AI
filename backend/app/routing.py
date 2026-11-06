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
        r"\bwhat (do|can) you see\b",
        r"\bwhat am i (looking at|holding|facing|pointing at)\b",
        r"\bwhat('s| is) (this|that)\b",
        r"\bdescribe (the |this )?(scene|room|place|view|this)\b",
        # Arabic (MSA + Levantine)
        _ar(r"[أا]مامي|[أا]مامك|قدامي|قدامك|الآن|الان|هلق|حاليا|حاليًا|حولي|هذا|هذه|هيدا|هيدي"),
        _ar(r"ترى|بتشوف|شايف"),
        # French
        r"\b(devant moi|maintenant|en ce moment|autour de moi|où suis-je)\b",
        r"\bqu'est-ce que (c'est|tu vois)\b",
        r"\bque vois-tu\b",
    ]),
    re.IGNORECASE,
)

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
