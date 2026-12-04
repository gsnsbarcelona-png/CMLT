import re
import unicodedata

TWEET_CHAR_LIMIT = 280
URL_PLACEHOLDER_LEN = 23
URL_PATTERN = re.compile(r"https?://\S+")

# Rangos que X cuenta como 1 (twitter-text v3: Latin, griego, cirilico,
# hebreo, arabe... y algunos signos de puntuacion). Todo lo demas cuenta 2:
# CJK, la mayoria de simbolos y la elipsis "…" (U+2026).
_WEIGHT_ONE_RANGES = (
    (0x0000, 0x10FF),
    (0x2000, 0x200D),
    (0x2010, 0x201F),
    (0x2032, 0x2037),
)

_ZWJ = 0x200D
_VS16 = 0xFE0F
_KEYCAP = 0x20E3


def _is_emoji_start(cp: int) -> bool:
    return (
        0x1F000 <= cp <= 0x1FAFF  # emojis, banderas (indicadores regionales), 🆚...
        or 0x2600 <= cp <= 0x27BF  # ✅ ⚔ ⭐-like dingbats y simbolos varios
        or 0x2B00 <= cp <= 0x2BFF  # ⬆ ⭐ ⭕
        or 0x2300 <= cp <= 0x23FF  # ⌛ ⏰ ⏳
        or cp in (0x3030, 0x303D, 0x3297, 0x3299)
    )


def _is_emoji_modifier(cp: int) -> bool:
    return (
        cp == _VS16
        or 0x1F3FB <= cp <= 0x1F3FF  # tonos de piel
        or 0xE0020 <= cp <= 0xE007F  # tags (banderas de subdivisiones)
        or cp == _KEYCAP
    )


def _char_weight(cp: int) -> int:
    for start, end in _WEIGHT_ONE_RANGES:
        if start <= cp <= end:
            return 1
    return 2


def _weighted_length(text: str) -> int:
    """Longitud segun las reglas de X: cada emoji (incluidas secuencias con
    ZWJ, tonos de piel, banderas y keycaps) cuenta 2; el resto de caracteres
    1 o 2 segun su rango Unicode."""
    cps = [ord(c) for c in unicodedata.normalize("NFC", text)]
    total = 0
    i = 0
    n = len(cps)
    while i < n:
        cp = cps[i]
        # Keycap: "1️⃣" = digito/#/* + (VS16) + U+20E3
        if chr(cp) in "0123456789#*":
            j = i + 1
            if j < n and cps[j] == _VS16:
                j += 1
            if j < n and cps[j] == _KEYCAP:
                total += 2
                i = j + 1
                continue
        if _is_emoji_start(cp):
            i += 1
            # Bandera: par de indicadores regionales
            if 0x1F1E6 <= cp <= 0x1F1FF and i < n and 0x1F1E6 <= cps[i] <= 0x1F1FF:
                i += 1
            while i < n:
                if _is_emoji_modifier(cps[i]):
                    i += 1
                elif cps[i] == _ZWJ and i + 1 < n:
                    i += 2
                else:
                    break
            total += 2
            continue
        total += _char_weight(cp)
        i += 1
    return total


def count_chars(text: str) -> int:
    """Conteo de caracteres como lo hace X (twitter-text v3).

    - Cada URL cuenta siempre 23 (acortador t.co), sin importar su largo.
    - Cada emoji cuenta 2, tambien las secuencias compuestas (👨‍👩‍👧, 👍🏽, 🇪🇸).
    - Letras latinas (con tildes y ñ), puntuacion habitual y la mayoria de
      alfabetos cuentan 1; CJK, simbolos y "…" cuentan 2.
    """
    without_urls = URL_PATTERN.sub("", text)
    url_count = len(URL_PATTERN.findall(text))
    return _weighted_length(without_urls) + url_count * URL_PLACEHOLDER_LEN


def within_limit(text: str) -> bool:
    return count_chars(text) <= TWEET_CHAR_LIMIT


def truncate(text: str, budget: int, ellipsis: str = "…") -> str:
    """Recorta `text` para que (con la elipsis) no pase de `budget` segun
    count_chars, cortando en el ultimo espacio razonable para no partir una
    palabra a la mitad."""
    if budget <= 0:
        return ""
    if count_chars(text) <= budget:
        return text
    room = budget - count_chars(ellipsis)
    cut = ""
    for ch in text:
        if count_chars(cut + ch) > room:
            break
        cut += ch
    last_space = cut.rfind(" ")
    if last_space > len(cut) * 0.6:  # no cortar si perderiamos demasiado texto
        cut = cut[:last_space]
    return cut.rstrip(" .,;:-") + ellipsis
