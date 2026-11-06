from analyzer import merge_ocr


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


SIGN_EN = [
    (box(0, 100, 200, 120), "DO NOT ENTER", 0.99),
    (box(0, 60, 200, 85), "Jg ~JI", 0.45),      # the Arabic line misread as Latin
    (box(10, 62, 60, 84), "€9149", 0.20),       # and a low-confidence scrap on it
    (box(0, 130, 200, 150), "AUTHORIZED VEHICLES ONLY", 0.95),
]
SIGN_AR = [
    (box(0, 55, 200, 90), "ممنوع الدخسول", 0.80),
    (box(0, 100, 200, 120), "DO NOT ENTER", 0.70),
]


def test_arabic_line_junk_is_dropped_and_arabic_words_are_kept():
    assert merge_ocr(SIGN_EN, SIGN_AR) == "DO NOT ENTER AUTHORIZED VEHICLES ONLY ممنوع الدخسول"


def test_english_only_frame_is_untouched_even_if_the_mixed_reader_returns_garbage():
    en = [(box(0, 0, 100, 20), "DO NOT ENTER", 0.99)]
    ar = [(box(0, 0, 100, 20), "D0 NOT ٤NTER", 0.6)]  # only one Arabic letter-like glyph: not real Arabic
    assert merge_ocr(en, ar) == "DO NOT ENTER"


def test_low_confidence_english_is_dropped_everywhere():
    assert merge_ocr([(box(0, 0, 50, 20), "xq", 0.1), (box(0, 30, 90, 50), "EXIT", 0.9)], []) == "EXIT"


def test_arabic_only_frame_and_empty_frame():
    assert merge_ocr([], [(box(0, 0, 100, 30), "مطعم الأمل", 0.9)]) == "مطعم الأمل"
    assert merge_ocr([], []) == ""


def test_english_on_a_different_line_survives_next_to_arabic():
    en = [(box(0, 200, 150, 220), "PHARMACY", 0.9)]
    ar = [(box(0, 0, 150, 30), "صيدلية", 0.9)]
    assert merge_ocr(en, ar) == "PHARMACY صيدلية"
