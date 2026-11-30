"""Decide whether a question is about NOW or about the PAST.

"What's in front of me?" has no meaning to match against stored frames: CLIP similarity between
that sentence and any frame is low, so it would fall under SEARCH_MIN_SCORE and always give
"I'm not sure". Such questions are answered from the newest frames instead (time filter).
"What was written on the door I just passed?" is a memory question and uses hybrid search.
"""
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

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
_EN_NUMBER = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "five": 5}
_AR_NUMBER = {
    "واحد": 1, "واحدة": 1, "اثنين": 2, "اثنتين": 2, "اتنين": 2,
    "ثلاث": 3, "ثلاثة": 3, "تلات": 3, "تلاتة": 3,
    "خمس": 5, "خمسة": 5,
}
_EN_TIME = re.compile(
    r"\b(?:(?P<prefix>before|earlier)\s+)?"
    r"(?P<number>\d+|a|an|one|two|three|five)\s+"
    r"(?P<unit>seconds?|minutes?|hours?)"
    r"(?:\s+(?P<suffix>ago|earlier|before))?\b",
    re.IGNORECASE,
)
_AR_TIME = re.compile(
    r"(?<![ء-ي])(?:قبل|منذ)\s+"
    r"(?:(?P<number>\d+|واحدة|واحد|اثنتين|اثنين|اتنين|ثلاثة|ثلاث|تلاتة|تلات|خمسة|خمس)\s+)?"
    r"(?P<unit>دقيقة|دقيقتين|دقائق|دقايق|دقيقه|ثانية|ثانيتين|ثواني|ثوان|ساعة|ساعتين|ساعات|ساعه)"
    r"(?![ء-ي])"
)
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def historical_seconds(text: str) -> int | None:
    """Duration for an explicit past-time phrase; otherwise None."""
    normalized = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", (text or "").lower()).translate(_AR_DIGITS)
    normalized = re.sub(r"[أإآ]", "ا", normalized)
    normalized = normalized.replace("ى", "ي")

    for match in _EN_TIME.finditer(normalized):
        if not (match.group("prefix") or match.group("suffix")):
            continue
        number = _EN_NUMBER.get(match.group("number"))
        amount = number if number is not None else int(match.group("number"))
        unit = match.group("unit")
        factor = 3600 if unit.startswith("hour") else 60 if unit.startswith("minute") else 1
        if 0 < amount * factor <= 7 * 24 * 3600:
            return amount * factor

    for match in _AR_TIME.finditer(normalized):
        unit = match.group("unit")
        number = match.group("number")
        if number is None:
            if unit in {"دقيقتين", "ثانيتين", "ساعتين"}:
                amount = 2
            elif unit in {"دقيقة", "دقيقه", "ثانية", "ساعة", "ساعه"}:
                amount = 1
            else:
                continue  # An unspecified plural is not an explicit duration.
        else:
            amount = _AR_NUMBER.get(number)
            if amount is None:
                amount = int(number)
        factor = 3600 if unit.startswith("ساع") else 1 if unit.startswith("ثان") or unit.startswith("ثوان") else 60
        if 0 < amount * factor <= 7 * 24 * 3600:
            return amount * factor
    return None


def broad_history_range(text: str, now: datetime | None = None) -> tuple[datetime, datetime] | None:
    """Lebanon-local calendar phrases, returned as UTC boundaries for storage queries."""
    normalized = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", (text or "").lower())
    local = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("Asia/Beirut"))
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if re.search(r"\b(yesterday)\b|(?:مبارح|امبارح|بالامس|بالأمس)", normalized):
        start = midnight - timedelta(days=1)
        return start.astimezone(timezone.utc), midnight.astimezone(timezone.utc)
    if re.search(r"\b(earlier today|earlier this morning|earlier this afternoon)\b|"
                 r"(?:بكير اليوم|اليوم بكير)", normalized):
        end = max(midnight, local - timedelta(minutes=10))
        return midnight.astimezone(timezone.utc), end.astimezone(timezone.utc)
    return None


_LAST_SEEN_EN = re.compile(r"\b(?:last (?:see|saw)|did i see .+ today)\b", re.IGNORECASE)
_LAST_SEEN_AR = re.compile(r"(?:آخر مرة|اخر مرة|إيمتى آخر|امتى اخر|وين آخر|وين اخر|شفت .+ اليوم)")


def is_last_seen(text: str) -> bool:
    """Object-history questions that need visual verification before answering."""
    return bool(_LAST_SEEN_EN.search(text or "") or _LAST_SEEN_AR.search(text or "")
                or re.search(r"\bhave you seen (?:my|the)\s+\w+", text or "", re.I))


def is_object_location(text: str) -> bool:
    """Ambiguous object-location requests should use verified last-seen evidence."""
    return bool(re.search(r"\b(?:where is|where's|where was|find)\s+(?:my|the)\s+\w+", text or "", re.I)
                or re.search(r"(?:وين|فين|اين|أين)\s+(?!(?:شفت|شفتي|رأيت|اخر|آخر)\b)(?:ال|هال)?[ء-ي]+", text or ""))


def is_recent_objects(text: str) -> bool:
    normalized = (text or "").lower()
    return bool(re.search(r"\b(?:what objects|which objects|what things)\b.*\b(?:recently|earlier)\b", normalized)
                or re.search(r"(?:شو|ما)\s+(?:الاشياء|الأشياء|اغراض|أغراض).*(?:مؤخرا|مؤخرًا|قبل)", normalized)
                # "What did I see a little while ago?" with no object named: list what was seen
                or re.search(r"\bwhat (?:did|have) (?:i|you|we) (?:just )?(?:see|seen)\b(?:\W+(?:recently|earlier|just now|"
                             r"a (?:little )?(?:while|moment|minute) ago|a few minutes ago))\W*$", normalized)
                or re.search(r"(?:رأي|شف|شاهد|ماذا|شو)[^؟?]*(?:منذ قليل|قبل قليل|من شوي|قبل شوي|من شوية|قبل شوية)", normalized))


def is_about_now(*texts: str) -> bool:
    """True if any text asks about the present and none points to the past.

    Pass the original transcript and its English translation: either may carry the cue.
    """
    texts = [t for t in texts if t]
    return any(_NOW.search(t) for t in texts) and not any(_PAST.search(t) for t in texts)
