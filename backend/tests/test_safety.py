import pytest

from app import safety


@pytest.mark.parametrize(
    "text",
    [
        "The path is safe.",
        "It looks clear ahead.",
        "All clear.",
        "There is no danger here.",
        "You can walk safely.",
        "هذا الطريق آمن",
        "لا خطر أمامك",
        "Le chemin est sûr.",
        "C'est sans danger.",
        "La voie est dégagée.",
    ],
)
def test_banned_claims_are_blocked(text):
    out, blocked = safety.review(text, "en")
    assert blocked and out == safety.not_sure("en")


@pytest.mark.parametrize(
    "text,lang",
    [
        ("There is a brown door with a sign that says Exit.", "en"),
        ("The sign clearly reads Pharmacy.", "en"),
        ("I'm not sure.", "en"),
        ("Je ne suis pas sûr.", "fr"),
        ("لست متأكدًا.", "ar"),
        ("A person is standing near a table.", "en"),
    ],
)
def test_normal_answers_pass(text, lang):
    out, blocked = safety.review(text, lang)
    assert not blocked and out == text


@pytest.mark.parametrize(
    "text,lang",
    [
        ("لا يوجد لافتة في الصورة، ولا有任何 نص مكتوب عليها.", "ar"),  # real 2B output
        ("أمامك هناك مirror طويل ومستطيل الشكل", "ar"),  # real 2B output
        ("مثل مضخة المياه وال taps.", "ar"),  # real 2B output
        ("There is a door 门 here.", "en"),
        ("The sign says صيدلية.", "en"),  # Arabic not read from any frame
    ],
)
def test_mixed_script_is_blocked(text, lang):
    assert safety.problem(text, lang) == "script"
    assert safety.review(text, lang) == (safety.not_sure(lang), True)


@pytest.mark.parametrize(
    "text,lang,ocr",
    [
        ("تقول اللافتة: «EXIT».", "ar", "EXIT"),
        ("The sign says صيدلية.", "en", "صيدلية مفتوحة"),
        ("La porte indique Sortie.", "fr", ""),  # French is Latin script
    ],
)
def test_quoting_ocr_text_is_allowed(text, lang, ocr):
    assert safety.problem(text, lang, allowed=ocr) is None


@pytest.mark.parametrize("lang", ["en", "ar", "fr"])
def test_fallback_phrases_pass_own_filter(lang):
    assert not safety.violates(safety.not_sure(lang))


def test_empty_answer_falls_back():
    assert safety.review("  ", "fr") == (safety.not_sure("fr"), True)


# --- relative times in the prompt ("about 3 minutes ago", not "in the first frame") ---
from datetime import datetime, timedelta, timezone  # noqa: E402

from app.search import Frame  # noqa: E402

NOW = datetime(2026, 11, 8, 14, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "seconds_ago, expected",
    [
        (5, "just now"),
        (-20, "just now"),  # other PC's clock a bit ahead
        (60, "about a minute ago"),
        (180, "about 3 minutes ago"),
        (3700, "about an hour ago"),
        (3 * 3600, "about 3 hours ago"),
    ],
)
def test_how_long_ago(seconds_ago, expected):
    ts = (NOW - timedelta(seconds=seconds_ago)).isoformat()
    assert safety.how_long_ago(ts, NOW) == expected


def test_how_long_ago_handles_z_and_bad_input():
    assert safety.how_long_ago("2026-11-08T14:27:00Z", NOW) == "about 3 minutes ago"
    assert safety.how_long_ago("2026-11-08T14:27:00", NOW) == "about 3 minutes ago"  # naive = UTC
    assert safety.how_long_ago("yesterday", NOW) == "at an unknown time"


def test_prompt_gives_relative_times_not_raw_timestamps():
    frames = [
        Frame(id=1, timestamp="2026-11-08T14:27:00+00:00", score=0.9, ocr_text="EXIT", objects=["door"]),
        Frame(id=2, timestamp="2026-11-08T14:29:55+00:00", score=0.8),
    ]
    p = safety.build_user_prompt("Where did I see the exit sign?", "en", frames, now=NOW)
    assert "seen about 3 minutes ago: text read: EXIT; objects: door" in p
    assert "seen just now: text read: none; objects: none" in p
    assert "2026-11-08" not in p


def test_system_prompt_forbids_talking_about_frames():
    assert "Never mention frames" in safety.SYSTEM_PROMPT
