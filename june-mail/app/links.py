"""Deterministic link extraction for June Mail.

Rule based, no network access. A URL is kept when it looks like it leads
somewhere useful (registration, application, event, document, survey)
and demoted when it looks like tracking or unsubscribe noise.
"""

import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

from .models import Link

TRACKING_PARAM_PREFIXES = ("utm_",)

TRACKING_PARAM_NAMES = {
    "gclid", "gclsrc", "gbraid", "wbraid", "dclid", "fbclid", "msclkid",
    "yclid", "twclid", "igshid", "mc_cid", "mc_eid", "ref", "ref_src",
    "ref_url", "spm", "trk", "trkcampaign", "vero_id", "vero_conv",
    "oly_anon_id", "oly_enc_id", "_hsenc", "_hsmi", "hsa_cam", "cmpid",
    "sr_share", "ncid", "mkt_tok",
}

CLICK_TRACKING_HOSTS = {
    "google.com", "www.google.com", "lnkd.in", "t.co", "goo.gl",
    "trk.email", "clicks.email.aws", "link.mailchimpusercontent.com",
    "campaign.mail.google.com", "t.mail.google.com", "ct.sendgrid.com",
}

NOISE_LINK_SUBSTRINGS = (
    "unsubscribe", "list-unsubscribe", "preferences", "manage-preferences",
    "email-preferences", "optout", "opt-out", "view-in-browser",
    "viewonline", "mailtrack", "/o.aspx",
)

SKIP_SCHEMES = ("mailto:", "javascript:", "tel:", "#", "data:", "cid:")

USEFUL_KINDS = {"registration", "application", "event", "document", "survey"}

_URL_RE = re.compile(r"""https?://[^\s<>"'\)\]\}]+""", re.IGNORECASE)

_BARE_DOMAIN_RE = re.compile(
    r"""(?<![@\w./-])(?:www\.)?[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)+/[\w\-/?&=%#.~+:@]*""",
    re.IGNORECASE,
)


def is_supported_scheme(value):
    """False for hrefs that are not fetchable web links."""
    return not value.strip().lower().startswith(SKIP_SCHEMES)


def is_noise_link(url):
    """True when a URL is unsubscribe/tracking noise with no reader value."""
    lowered = url.lower()
    return any(hint in lowered for hint in NOISE_LINK_SUBSTRINGS)


def classify_link(url, anchor_text=""):
    """Label a link by apparent purpose. Pure string matching."""
    haystack = f"{url} {anchor_text}".lower()

    if any(h in haystack for h in ("register", "registration", "rsvp", "signup", "sign-up", "enroll")):
        return "registration"

    if any(h in haystack for h in ("apply", "application", "submit", "form", "admit")):
        return "application"

    if any(h in haystack for h in ("event", "webinar", "meet.google", "zoom.us", "agenda", "schedule")):
        return "event"

    if any(h in haystack for h in ("attachment", "download", ".pdf", "drive.google", "docs.google")):
        return "document"

    if any(h in haystack for h in ("unsubscribe", "preferences", "optout")):
        return "unsubscribe"

    if any(h in haystack for h in ("survey", "feedback", "review")):
        return "survey"

    return "other"


def is_useful_link(link):
    """A link counts as useful unless it is clearly noise."""
    if link.is_tracking or is_noise_link(link.url):
        return False

    return link.kind in USEFUL_KINDS


def unwrap_click_tracking(url):
    """Recover the real destination from a click-tracking wrapper.

    Returns the input unchanged when the URL is not a known wrapper, so
    this is always safe to call.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return url

    if parts.hostname is None or parts.hostname.lower() not in CLICK_TRACKING_HOSTS:
        return url

    for key, value in parse_qsl(parts.query):
        if key.lower() in {"q", "url", "u", "target"} and value.startswith("http"):
            return value

    return url


def clean_url(url):
    """Strip tracking parameters.

    Returns (cleaned_url, removed_any_param). Scheme and path are never
    touched so a working link cannot be broken by cleaning.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return url, False

    if not parts.query:
        return url, False

    kept = []
    removed = False

    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        lowered = key.lower()

        if lowered in TRACKING_PARAM_NAMES or lowered.startswith(TRACKING_PARAM_PREFIXES):
            removed = True
            continue

        kept.append((key, value))

    if not removed:
        return url, False

    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment)), True


def _make_link(url, context=""):
    unwrapped = unwrap_click_tracking(url)
    cleaned, removed_param = clean_url(unwrapped)

    link = Link(
        url=cleaned,
        context=context.strip(),
        kind=classify_link(cleaned, context),
    )

    link.is_tracking = bool(removed_param and link.kind == "other")

    return link


def extract_links_from_html(html):
    """Collect anchor hrefs from an HTML body."""
    if not html:
        return []

    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []

    links = []

    for anchor in BeautifulSoup(html, "html.parser").find_all("a"):
        href = (anchor.get("href") or "").strip()

        if not href or not is_supported_scheme(href):
            continue

        links.append(_make_link(href, anchor.get_text(separator=" ", strip=True)))

    return links


def _trailing_context(text, start, width=60):
    """
    Short snippet of prose immediately before a URL.

    The window stops at a previous URL or a sentence break so one link's
    keywords cannot bleed into the next link's classification.
    """
    left = max(0, start - width)
    window = text[left:start]

    for separator in _URL_RE.findall(window):
        cut = window.rfind(separator)

        if cut != -1:
            window = window[cut + len(separator):]

    for separator in (". ", "\n", "; ", ", "):
        cut = window.rfind(separator)

        if cut != -1:
            window = window[cut + len(separator):]

    return window.strip()


def extract_links_from_text(text):
    """Collect full URLs and bare domains from plain text."""
    if not text:
        return []

    links = []

    for match in _URL_RE.finditer(text):
        url = match.group(0).rstrip(".,;:!?")

        if not url:
            continue

        start = match.start()
        links.append(_make_link(url, _trailing_context(text, start)))

    remainder = _URL_RE.sub(" ", text)

    for match in _BARE_DOMAIN_RE.finditer(remainder):
        candidate = match.group(0).rstrip(".,;:!?")

        if not candidate:
            continue

        start = match.start()
        links.append(_make_link(f"https://{candidate}", _trailing_context(remainder, start)))

    return links


def extract_links(text, html=""):
    """Merge HTML anchors and plain-text URLs into one deduplicated list.

    HTML anchors come first because anchor text gives better context for
    classification. First-appearance order is preserved.
    """
    seen = set()
    ordered = []

    for link in extract_links_from_html(html) + extract_links_from_text(text):
        key = link.url.rstrip("/")

        if key in seen:
            continue

        seen.add(key)
        ordered.append(link)

    return ordered


def filter_useful_links(links):
    """Keep only links that look useful to a reader."""
    return [link for link in links if is_useful_link(link)]
