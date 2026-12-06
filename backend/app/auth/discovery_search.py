"""Keep saved catalogue searches free of recognizable private identifiers."""
import re
import unicodedata

PUBLIC_CODE = re.compile(r'(?<![\d.])[0-9]{2}\.[0-9]{2}\.[0-9]{2}(?![\d.])')
NUMERICAL_INPUT = re.compile(r"[\d .,+()№\u2010-\u2015-]+")
FORMATTED_IDENTIFIER = re.compile(r'\d(?:[ .,+()№\u2010-\u2015-]*\d){6,}')
SEARCH_TEXT = re.compile(r"[\w .,&+()'«»№\u2010-\u2015-]*")
ASCII_RUN = re.compile(r'[a-z0-9_-]{20,}', re.I)
TOKEN_LABEL = re.compile(r'\b(?:токен|token|key|ключ|bearer)\s+[a-z0-9_-]{16,}\b', re.I)
UUID = re.compile(r'(?<![0-9a-f])[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}(?![0-9a-f])', re.I)


def public_search(value: str) -> str:
    public_value = ' '.join(unicodedata.normalize('NFC', value).split())
    if not public_value:
        return ''
    value = unicodedata.normalize('NFKC', public_value.replace('№', ' '))
    without_codes = PUBLIC_CODE.sub('x', value)
    number_text = re.sub(r'\b(?:серия|номер|series|number)\b', ' ', without_codes, flags=re.I)
    token_like = any(match.group() == value or re.search(r'[0-9_]', match.group()) for match in ASCII_RUN.finditer(value))
    if (len(value) > 120 or not SEARCH_TEXT.fullmatch(value) or token_like or TOKEN_LABEL.search(value) or UUID.search(value)
            or NUMERICAL_INPUT.fullmatch(without_codes) or FORMATTED_IDENTIFIER.search(number_text)):
        raise ValueError('public_search_only')
    return public_value
