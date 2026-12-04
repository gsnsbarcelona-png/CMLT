from app.services.char_count import TWEET_CHAR_LIMIT, count_chars, within_limit


def test_ascii_text():
    assert count_chars("hola mundo") == len("hola mundo")


def test_url_counts_as_23_regardless_of_length():
    short = "mira https://x.co esto"
    long = "mira https://example.com/una/url/muy/larga/con/muchos/segmentos esto"
    assert count_chars(short) == len("mira  esto") + 23
    assert count_chars(long) == len("mira  esto") + 23


def test_multiple_urls():
    text = "https://a.com y también https://b.com/algo"
    without_urls = " y también "
    assert count_chars(text) == len(without_urls) + 23 * 2


def test_emoji_counts_as_two():
    assert count_chars("hola 😀") == len("hola ") + 2
    assert count_chars("✅ 🔥 🆚") == 2 + 1 + 2 + 1 + 2


def test_emoji_sequences_count_as_two():
    assert count_chars("👍🏽") == 2  # tono de piel
    assert count_chars("👨‍👩‍👧") == 2  # ZWJ
    assert count_chars("🇪🇸") == 2  # bandera
    assert count_chars("1️⃣") == 2  # keycap
    assert count_chars("❤️") == 2  # VS16


def test_spanish_letters_and_punctuation_count_as_one():
    assert count_chars("¿Quién ganó? ¡Año increíble! — “sí”") == len("¿Quién ganó? ¡Año increíble! — “sí”")


def test_ellipsis_and_cjk_count_as_two():
    assert count_chars("…") == 2
    assert count_chars("日本") == 4


def test_truncate_respects_weighted_budget():
    from app.services.char_count import truncate

    text = "🔥" * 50
    cut = truncate(text, 21)
    assert count_chars(cut) <= 21
    assert cut.endswith("…")


def test_exact_boundary():
    text_280 = "a" * 280
    text_281 = "a" * 281
    assert count_chars(text_280) == TWEET_CHAR_LIMIT
    assert within_limit(text_280) is True
    assert count_chars(text_281) == TWEET_CHAR_LIMIT + 1
    assert within_limit(text_281) is False


def test_empty_string():
    assert count_chars("") == 0
    assert within_limit("") is True
