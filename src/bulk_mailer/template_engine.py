"""Template rendering engine for per-recipient personalization."""

from __future__ import annotations

import html as html_lib
import re
from html.parser import HTMLParser

from bulk_mailer.models import EmailTemplate, PlaceholderConfig, Recipient, RenderedEmail
from bulk_mailer.validators import sanitize_header_value

EXTRA_PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
IGNORED_HTML_TAGS = frozenset({"style", "script", "head"})
BLOCK_HTML_TAGS = frozenset({"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4"})
DANGEROUS_PREVIEW_TAG_RE = re.compile(
    r"<\s*(script|iframe|object|embed|form|base)\b[^>]*>.*?<\s*/\s*\1\s*>|"
    r"<\s*(script|iframe|object|embed|meta|base)\b[^>]*/?>",
    re.IGNORECASE | re.DOTALL,
)
EVENT_HANDLER_ATTR_RE = re.compile(
    r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)
DANGEROUS_URI_ATTR_RE = re.compile(
    r"""(\s+(?:href|src|action)\s*=\s*)(["']?)\s*(?:javascript|vbscript|data)\s*:[^"'\s>]*\2""",
    re.IGNORECASE,
)
PREVIEW_CSP_META = (
    '<meta charset="utf-8">'
    '<meta http-equiv="Content-Security-Policy" '
    "content=\"default-src 'none'; style-src 'unsafe-inline'; img-src https:;\">"
)


def sanitize_html_for_preview(html_content: str) -> str:
    """Strip active script/iframe/event content and add strict CSP for local browser preview."""
    cleaned = DANGEROUS_PREVIEW_TAG_RE.sub("", html_content)
    cleaned = EVENT_HANDLER_ATTR_RE.sub("", cleaned)
    cleaned = DANGEROUS_URI_ATTR_RE.sub(r'\1"#"', cleaned)
    return f"<!DOCTYPE html><html><head>{PREVIEW_CSP_META}</head><body>{cleaned}</body></html>"


class _HtmlToTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip_depth: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        if tag_lower in IGNORED_HTML_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and tag_lower in BLOCK_HTML_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in IGNORED_HTML_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        lines = [line.strip() for line in raw.splitlines()]
        return "\n".join(line for line in lines if line)


def html_to_plain_text(html_content: str) -> str:
    """Convert HTML content to clean readable plain text for multipart fallback."""
    parser = _HtmlToTextParser()
    parser.feed(html_content)
    parser.close()
    return parser.get_text()


def _resolve_value(
    raw_value: str,
    default_value: str,
    allow_fallback: bool,
    token_used: bool,
    field_label: str,
) -> str:
    cleaned = raw_value.strip()
    if cleaned:
        return cleaned
    if not token_used:
        return ""
    if allow_fallback:
        return default_value
    raise ValueError(f"Thiếu {field_label} cho người nhận này (và chưa bật giá trị mặc định).")


def _single_pass_replace(
    text: str,
    exact_tokens: dict[str, str],
    extra_fields: dict[str, str],
    *,
    escape_html: bool,
) -> str:
    """Replace all placeholders in a single regex pass to prevent double substitution."""
    patterns: list[str] = []
    # Longest exact tokens first to avoid partial prefix matches
    for token in sorted(exact_tokens.keys(), key=len, reverse=True):
        if token:
            patterns.append(re.escape(token))
    if extra_fields:
        patterns.append(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
    if not patterns:
        return text

    combined_re = re.compile("|".join(patterns))

    def _replace_match(match: re.Match[str]) -> str:
        matched_text = match.group(0)
        if matched_text in exact_tokens:
            value = exact_tokens[matched_text]
        else:
            extra_key = match.group(1)
            if extra_key is None or extra_key not in extra_fields:
                return matched_text
            value = extra_fields[extra_key]
        return html_lib.escape(value) if escape_html else value

    return combined_re.sub(_replace_match, text)


def detect_placeholders(
    template: EmailTemplate,
    config: PlaceholderConfig | None = None,
) -> tuple[str, ...]:
    """Return ordered unique placeholders currently present in subject or body."""
    cfg = config or PlaceholderConfig()
    combined = f"{template.subject}\n{template.body}"
    found: list[str] = []

    for token in (cfg.name_token, cfg.contract_token):
        if token and token in combined and token not in found:
            found.append(token)

    for match in EXTRA_PLACEHOLDER_PATTERN.finditer(combined):
        full_token = match.group(0)
        if full_token not in found:
            found.append(full_token)

    return tuple(found)


def render_email_for_recipient(
    template: EmailTemplate,
    recipient: Recipient,
    config: PlaceholderConfig | None = None,
) -> RenderedEmail:
    """Render personalized subject and body for one recipient in a single pass."""
    cfg = config or PlaceholderConfig()
    combined = f"{template.subject}\n{template.body}"

    name_used = bool(cfg.name_token and cfg.name_token in combined)
    contract_used = bool(cfg.contract_token and cfg.contract_token in combined)

    resolved_name = _resolve_value(
        recipient.full_name,
        cfg.default_name,
        cfg.allow_empty_fallback,
        name_used,
        "tên người nhận",
    )
    resolved_contract = _resolve_value(
        recipient.contract_number,
        cfg.default_contract,
        cfg.allow_empty_fallback,
        contract_used,
        "số hợp đồng",
    )

    exact_tokens: dict[str, str] = {}
    if cfg.name_token:
        exact_tokens[cfg.name_token] = resolved_name
    if cfg.contract_token:
        exact_tokens[cfg.contract_token] = resolved_contract

    extra_fields = dict(recipient.extra_fields)

    rendered_subject = sanitize_header_value(
        _single_pass_replace(template.subject, exact_tokens, extra_fields, escape_html=False)
    )
    rendered_body = _single_pass_replace(
        template.body,
        exact_tokens,
        extra_fields,
        escape_html=template.is_html,
    )
    return RenderedEmail(
        subject=rendered_subject,
        body=rendered_body,
        is_html=template.is_html,
    )
