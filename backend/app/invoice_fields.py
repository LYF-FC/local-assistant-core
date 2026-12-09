"""Bounded deterministic labeled invoice candidates; no model or file/network parser."""

import hashlib
import re
import unicodedata
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FIELDS = ("issuer", "invoice_number", "issued_on", "due_on", "total", "currency")
LIMITS = {
    "issuer": 160,
    "invoice_number": 96,
    "issued_on": 10,
    "due_on": 10,
    "total": 16,
    "currency": 3,
}
CURRENCIES = {"EUR", "USD", "GBP", "CHF", "CAD"}
# Bump when the extraction rules change; clients keep reading records saved under older versions.
EXTRACTOR = "invoice-labels-v2"
# Whole labels only: subtotals, tax lines, a bare "date" and mail headers stay unlisted.
LABELS = {
    "issuer": (
        "issuer",
        "supplier",
        "vendor",
        "seller",
        "issued by",
        "fournisseur",
        "vendeur",
        "émetteur",
        "emetteur",
        "émis par",
        "proveedor",
        "emisor",
        "emitido por",
    ),
    "invoice_number": (
        "invoice number",
        "invoice no",
        "invoice #",
        "invoice n°",
        "facture n°",
        "facture no",
        "n° facture",
        "n° de facture",
        "numéro facture",
        "numéro de facture",
        "numero de facture",
        "número de factura",
        "numero de factura",
        "n° de factura",
        "factura n°",
    ),
    "issued_on": (
        "invoice date",
        "issue date",
        "date of issue",
        "date de facture",
        "date de la facture",
        "date d'émission",
        "fecha de factura",
        "fecha de la factura",
        "fecha de emisión",
    ),
    "due_on": (
        "due date",
        "payment due date",
        "échéance",
        "echeance",
        "date d'échéance",
        "date limite de paiement",
        "fecha de vencimiento",
    ),
    "total": (
        "total",
        "total amount",
        "grand total",
        "total due",
        "total amount due",
        "amount due",
        "total ttc",
        "montant ttc",
        "montant total ttc",
        "total à payer",
        "net à payer",
        "importe total",
        "total a pagar",
    ),
    "currency": ("currency", "invoice currency", "devise", "moneda"),
}
BY_LABEL = {label: field for field, labels in LABELS.items() for label in labels}
MONTHS = {
    name: number
    for names in (
        "january february march april may june july august september october november december",
        "jan feb mar apr may jun jul aug sep oct nov dec",
        "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
        "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    )
    for number, name in enumerate(names.split(), 1)
} | {"sept": 9, "fevrier": 2, "aout": 8, "decembre": 12, "setiembre": 9}
DAY_FIRST = re.compile(
    r"([0-9]{1,2})(?:er|st|nd|rd|th)?(?: de |[ -])([^\W\d_]+)\.?(?: del? |,? |-)([0-9]{4})"
)
MONTH_FIRST = re.compile(r"([^\W\d_]+)\.? ([0-9]{1,2})(?:st|nd|rd|th)?,? ([0-9]{4})")
MARKER = r"(?:EUR|USD|GBP|CHF|CAD|€|£|\$)"
AMOUNT = re.compile(
    rf"(?P<sign>-?) *(?P<before>{MARKER})? *(?P<inner>-?)"
    r"(?P<whole>[0-9]{1,3}(?P<group>[ ,.'’])[0-9]{3}(?:(?P=group)[0-9]{3})*|[0-9]+)"
    rf"(?P<point>[.,])(?P<cents>[0-9]{{2}}) *(?P<after>{MARKER})?",
    re.IGNORECASE,
)
SPACES = dict.fromkeys((0x00A0, 0x2009, 0x202F), " ")  # no-break and thin spaces


def label_key(label):
    """Matching form of a label. Evidence always keeps the original line."""
    text = unicodedata.normalize("NFC", label).replace("’", "'").replace("º", "°")
    return " ".join(text.split()).casefold().removesuffix(".").rstrip()


def written_date(raw):
    """ISO form of a date with one possible reading; anything else is returned unchanged."""
    text = " ".join(unicodedata.normalize("NFC", raw).split()).casefold()
    if match := re.fullmatch(r"([0-9]{4})/([0-9]{2})/([0-9]{2})", text):
        year, month, day = int(match[1]), int(match[2]), int(match[3])
    elif match := re.fullmatch(r"([0-9]{1,2})([/.-])([0-9]{1,2})\2([0-9]{4})", text):
        first, second, year = int(match[1]), int(match[3]), int(match[4])
        # Day/month order is never guessed from a language or locale.
        if first <= 12 and second <= 12 and first != second:
            return raw
        day, month = (second, first) if second > 12 else (first, second)
    elif (match := DAY_FIRST.fullmatch(text)) and match[2] in MONTHS:
        day, month, year = int(match[1]), MONTHS[match[2]], int(match[3])
    elif (match := MONTH_FIRST.fullmatch(text)) and match[1] in MONTHS:
        month, day, year = MONTHS[match[1]], int(match[2]), int(match[3])
    else:
        return raw
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return raw


def written_amount(raw):
    """Plain form of a two-decimal amount with consistent grouping and at most one marker."""
    # Only single spaces group digits; a wider gap may separate two layout columns.
    match = AMOUNT.fullmatch(raw.translate(SPACES))
    if (
        not match
        or (match["before"] and match["after"])
        or (match["sign"] and match["inner"])
        or match["group"] == match["point"]
    ):
        return raw
    whole = re.sub("[^0-9]", "", match["whole"])
    return f"{match['sign'] or match['inner']}{whole}.{match['cents']}"


def read(field, raw):
    """Interpret one extracted value. Human decisions still go through the strict normalize()."""
    if field in {"issued_on", "due_on"}:
        raw = written_date(raw)
    elif field == "total":
        raw = written_amount(raw)
    elif field in {"issuer", "invoice_number"} and re.search(r"\s{3}", raw):
        raise ValueError("Several layout columns on one line")
    return normalize(field, raw)


def normalize(field, value):
    value = value.strip()
    if (
        not value
        or len(value) > LIMITS[field]
        or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value)
    ):
        raise ValueError("Unsupported field value")
    if field in {"issued_on", "due_on"}:
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("ISO date required")
    elif field == "total":
        if not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,8})[.,][0-9]{2}", value):
            raise ValueError("Explicit decimal amount required")
        value = format(Decimal(value.replace(",", ".")), ".2f")
        if Decimal(value) == 0:
            value = "0.00"
    elif field == "currency":
        value = value.upper()
        if value not in CURRENCIES:
            raise ValueError("Unsupported currency")
    return value


def evidence(source, line):
    lines = source.content_text.split("\n")
    if not 1 <= line <= len(lines):
        raise ValueError("Invalid evidence line")
    quote = lines[line - 1]
    if len(quote) > 256 or len(quote.encode()) > 1024:
        raise ValueError("Evidence line too large")
    spans = source.extraction_json["page_spans"] if source.extraction_json else []
    return {
        "line": line,
        "quote": quote,
        "pages": [s["page"] for s in spans if s["start_line"] <= line <= s["end_line"]],
    }


def prepare(source):
    lines = source.content_text.split("\n")
    candidates = {field: [] for field in FIELDS}
    truncated = len(lines) > 1000
    for number, line in enumerate(lines[:1000], 1):
        if len(line) > 256 or len(line.encode()) > 1024:
            truncated = True
            continue
        label, separator, raw = line.lstrip("\ufeff").partition(":")
        if not separator:
            label, separator, raw = line.partition("=")
        field = BY_LABEL.get(label_key(label))
        if not separator or not field:
            continue
        if len(candidates[field]) >= 3:
            truncated = True
            continue
        raw = raw.strip()
        try:
            value, issue = read(field, raw), None
        except ValueError:
            value, issue = None, "unsupported_format"
        candidates[field].append(
            {"raw": raw, "value": value, "issue": issue, "evidence": evidence(source, number)}
        )
    return {
        "extractor": EXTRACTOR,
        "source": {
            "revision": source.revision,
            "sha256": source.sha256,
            "text_sha256": hashlib.sha256(source.content_text.encode()).hexdigest(),
            "ocr_uncertain": bool(
                source.extraction_json
                and source.extraction_json["engine"] == "poppler-tesseract-v1"
            ),
        },
        "candidates": candidates,
        "truncated": truncated,
        "decisions": None,
    }


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["confirmed", "unknown"]
    value: str | None = Field(default=None, max_length=160)
    line: int | None = Field(default=None, strict=True, ge=1)
    note: str = Field(default="", max_length=160)

    @field_validator("value", "note")
    @classmethod
    def safe_text(cls, value):
        if value is not None and any(
            ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value
        ):
            raise ValueError("Printable field text required")
        return value


class Decisions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issuer: Decision
    invoice_number: Decision
    issued_on: Decision
    due_on: Decision
    total: Decision
    currency: Decision


def review(source, decisions):
    result = {}
    for field in FIELDS:
        item = getattr(decisions, field)
        if item.state == "unknown":
            if item.value is not None or item.line is not None:
                raise ValueError("Unknown fields cannot claim values/evidence")
            result[field] = {"state": "unknown", "value": None, "note": item.note, "evidence": None}
            continue
        if item.value is None:
            raise ValueError("Confirmed value required")
        value = normalize(field, item.value)
        if item.line is None and not item.note.strip():
            raise ValueError("Manual original-check note required")
        result[field] = {
            "state": "confirmed",
            "value": value,
            "note": item.note,
            "evidence": evidence(source, item.line) if item.line else None,
        }
    issue, due = result["issued_on"]["value"], result["due_on"]["value"]
    if issue and due and due < issue:
        raise ValueError("Due date precedes invoice date")
    return result


def key(value):
    return " ".join(value.casefold().split()) if value else None
