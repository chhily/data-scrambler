"""Column detection and value scrambling. No database code here."""
import datetime as dt
import hashlib
import hmac
import random
import re
import secrets
from decimal import Decimal

FIRST = "Dara Sophea Vibol Bopha Rithy Sreyneang Visal Chanthou Piseth Malis Kosal Theary".split()
LAST = "Sok Chan Kim Chea Ly Heng Meas Keo Nhem Pich Seng Touch".split()
PLACES = ["Phnom Penh", "Siem Reap", "Battambang", "Kampot", "Takeo", "Kandal", "Kratie", "Pursat"]
METHODS = ("fake", "mask", "jitter", "redact", "null", "keep")

STRING_TYPES = {"char", "varchar", "nchar", "nvarchar"}
LOB_TYPES = {"text", "ntext"}
DATE_TYPES = {"date", "datetime", "datetime2", "smalldatetime", "datetimeoffset"}
INT_LIMITS = {"tinyint": (0, 255), "smallint": (-32768, 32767),
              "int": (-2**31, 2**31 - 1), "bigint": (-2**63, 2**63 - 1)}
NUMBER_TYPES = set(INT_LIMITS) | {"decimal", "numeric", "money", "smallmoney", "float", "real"}


def detect(column, sql_type, samples):
    """Guess what a column holds from its name, SQL type and sample values."""
    name = " " + re.sub(r"[^\w]+|_", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", column)).lower().strip() + " "

    def has(words):
        return re.search(f" ({words}) ", name) is not None

    if sql_type in DATE_TYPES:
        return "date"
    if sql_type in NUMBER_TYPES:
        if has("salary|price|amount|balance|income|wage|cost|total|pay"):
            return "money"
        return "id" if has("id|account|phone|card|passport|nid|ssn") else "number"
    if sql_type not in STRING_TYPES | LOB_TYPES:
        return "other"
    values = [str(v).strip() for v in samples if str(v).strip()]

    def most(pattern):
        return bool(values) and sum(bool(re.fullmatch(pattern, v)) for v in values) / len(values) >= 0.8

    if has("e ?mail") or most(r"[^\s@]+@[^\s@]+\.[^\s@]+"):
        return "email"
    if has("phone|mobile|tel|telephone|contact"):
        return "phone"
    if has("id|uuid|passport|nid|ssn|account|acc|iban|card|code|no|number|password|token"):
        return "id"
    if has("(product|company|item|file) name"):
        return "text"
    if has("name|fullname|firstname|lastname|surname|customer|employee"):
        return "name"
    if has("address|city|province|street|village|location"):
        return "address"
    if most(r"(\+|0)[\d ().-]{7,}"):
        return "phone"
    if len(values) >= 20 and len(set(values)) <= 10:
        return "category"
    return "text"


def suggest(kind, sql_type, is_key):
    if is_key or kind in ("category", "other"):
        return "keep"
    if sql_type in LOB_TYPES:
        return "redact"
    return {"email": "fake", "phone": "fake", "name": "fake", "address": "fake", "id": "fake",
            "date": "jitter", "money": "jitter", "number": "jitter", "text": "redact"}[kind]


class Scrambler:
    """The same value gets the same result in every table during one run.

    The secret is random for each run and never saved, so results can't be recomputed later.
    """

    def __init__(self, secret=None):
        self.secret = secret or secrets.token_bytes(32)
        self.cache = {}
        self.used = {}

    def _rng(self, *parts):
        digest = hmac.new(self.secret, "\x1f".join(map(str, parts)).encode(), hashlib.sha256).digest()
        return random.Random(digest)

    def value(self, value, kind, method, sql_type, max_len=None):
        if value is None or method == "keep":
            return value
        if method == "null":
            return None
        if method == "redact":
            if sql_type not in STRING_TYPES | LOB_TYPES:
                raise ValueError("redact only works on text columns")
            return "[redacted]"[:max_len]
        if method == "mask":
            if sql_type not in STRING_TYPES:
                raise ValueError("mask only works on text columns")
            text = str(value).rstrip()
            show = 3 if len(text) > 6 else 1 if len(text) > 3 else 0
            return text[:show] + "*" * (len(text) - show)
        if method == "jitter":
            return self._jitter(value, sql_type)
        if method != "fake":
            raise ValueError(f"unknown method: {method}")
        if sql_type not in STRING_TYPES:
            raise ValueError("fake only works on text columns")
        return self._fake(str(value).rstrip(), kind, max_len)

    def _fake(self, text, kind, max_len):
        if text == "":
            return text
        key = (kind, text.casefold())
        cached = self.cache.get(key)
        # Reuse across columns of different lengths, as long as the value fits.
        if cached is not None and (not max_len or len(cached) <= max_len):
            return cached
        unique = kind in ("email", "phone", "id")
        used = self.used.setdefault(kind, set())
        for attempt in range(1000):
            r = self._rng(kind, text.casefold(), attempt)
            if kind == "email":
                tail = "@example.com"
                local = f"{r.choice(FIRST)}.{r.choice(LAST)}{r.randrange(10**6)}".lower()
                out = (local[: max_len - len(tail)] if max_len else local) + tail
            elif kind == "name":
                out = f"{r.choice(LAST)} {r.choice(FIRST)}"
            elif kind == "address":
                out = r.choice(PLACES)
            else:
                out = self._reshape(text, r, 3 if kind == "phone" else 0)
            out = out[:max_len]
            if not unique or (out.casefold() not in used and out.casefold() != text.casefold()):
                used.add(out.casefold())
                self.cache[key] = out
                return out
        raise ValueError(f"cannot make enough different fake {kind} values; use 'keep' or 'redact'")

    @staticmethod
    def _reshape(text, r, keep_digits):
        seen = 0
        out = []
        for c in text:
            if c.isascii() and c.isdigit():
                out.append(c if seen < keep_digits else str(r.randrange(10)))
                seen += 1
            elif c.isascii() and c.isalpha():
                letter = chr(ord("a") + r.randrange(26))
                out.append(letter.upper() if c.isupper() else letter)
            else:
                out.append(c)
        return "".join(out)

    def _jitter(self, value, sql_type):
        r = self._rng("jitter", sql_type, value)
        if sql_type in DATE_TYPES:
            days = dt.timedelta(days=r.choice((-1, 1)) * r.randint(1, 30))
            try:
                return value + days
            except OverflowError:
                return value - days
        if sql_type not in NUMBER_TYPES:
            raise ValueError("jitter only works on dates and numbers")
        factor = r.uniform(0.9, 1.1)
        if isinstance(value, Decimal):
            return (value * Decimal(str(round(factor, 4)))).quantize(value)
        if sql_type in INT_LIMITS:
            low, high = INT_LIMITS[sql_type]
            return max(low, min(high, round(value * factor)))
        return value * factor
