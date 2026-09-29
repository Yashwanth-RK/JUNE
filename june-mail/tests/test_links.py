"""Tests for link extraction.

All URLs are synthetic example.org/example.com hosts.
"""

from app import links
from tests.fixtures import sample_event_thread_body


class TestCleanUrl:

    def test_strips_utm_parameters(self):
        cleaned, removed = links.clean_url(
            "https://example.org/event?utm_source=mail&utm_medium=email&id=42"
        )

        assert cleaned == "https://example.org/event?id=42"
        assert removed is True

    def test_keeps_meaningful_parameters(self):
        url = "https://example.org/page?id=42&ref=news"

        cleaned, removed = links.clean_url(url)

        assert "id=42" in cleaned
        assert "ref=news" not in cleaned

    def test_no_query_is_unchanged(self):
        url = "https://example.org/page"

        assert links.clean_url(url) == (url, False)

    def test_no_tracking_parameters_is_unchanged(self):
        url = "https://example.org/page?id=42"

        assert links.clean_url(url) == (url, False)

    def test_preserves_path(self):
        cleaned, _ = links.clean_url(
            "https://example.org/a/b/c?utm_campaign=x"
        )

        assert cleaned.startswith("https://example.org/a/b/c")


class TestUnwrapClickTracking:

    def test_unwraps_google_redirect(self):
        wrapper = (
            "https://www.google.com/url?q=https://example.org/register"
            "&sa=D&source=mail"
        )

        assert links.unwrap_click_tracking(wrapper) == "https://example.org/register"

    def test_unwraps_linkedin_redirect(self):
        wrapper = "https://lnkd.in/s/abc123"

        assert links.unwrap_click_tracking(wrapper) == wrapper

    def test_non_wrapper_unchanged(self):
        url = "https://example.org/register"

        assert links.unwrap_click_tracking(url) == url

    def test_wrapper_without_target_unchanged(self):
        wrapper = "https://www.google.com/url?sa=D"

        assert links.unwrap_click_tracking(wrapper) == wrapper


class TestClassifyLink:

    def test_registration(self):
        assert links.classify_link("https://example.org/register") == "registration"

    def test_application(self):
        assert links.classify_link("https://example.org/apply") == "application"

    def test_event(self):
        assert links.classify_link("https://eventbrite.example.com/e/1") == "event"

    def test_document(self):
        assert links.classify_link("https://example.org/notice.pdf") == "document"

    def test_unsubscribe(self):
        assert links.classify_link("https://example.org/unsubscribe") == "unsubscribe"

    def test_anchor_text_influences_classification(self):
        kind = links.classify_link(
            "https://example.org/go",
            anchor_text="Register now",
        )

        assert kind == "registration"

    def test_unknown_is_other(self):
        assert links.classify_link("https://example.org/") == "other"


class TestIsNoiseLink:

    def test_unsubscribe_is_noise(self):
        assert links.is_noise_link("https://example.org/unsubscribe?id=1") is True

    def test_manage_preferences_is_noise(self):
        assert links.is_noise_link("https://example.org/manage-preferences") is True

    def test_registration_is_not_noise(self):
        assert links.is_noise_link("https://example.org/register") is False


class TestIsUsefulLink:

    def test_registration_is_useful(self):
        found = links.extract_links_from_text("See https://example.org/register now")

        assert any(links.is_useful_link(link) for link in found)

    def test_unsubscribe_is_not_useful(self):
        found = links.extract_links_from_text(
            "Unsubscribe at https://example.org/unsubscribe"
        )

        assert not any(links.is_useful_link(link) for link in found)

    def test_bare_unknown_url_is_not_useful(self):
        found = links.extract_links_from_text("Visit https://example.org/page")

        assert not any(links.is_useful_link(link) for link in found)


class TestExtractLinksFromText:

    def test_extracts_full_url(self):
        found = links.extract_links_from_text("Go to https://example.org/register now")

        assert found[0].url == "https://example.org/register"

    def test_strips_trailing_punctuation(self):
        found = links.extract_links_from_text(
            "Register at https://example.org/register."
        )

        assert found[0].url == "https://example.org/register"

    def test_extracts_bare_domain(self):
        found = links.extract_links_from_text("Visit example.org/event for details")

        assert found[0].url == "https://example.org/event"

    def test_ignores_email_addresses(self):
        found = links.extract_links_from_text(
            "Contact person@example.org for help"
        )

        assert found == []

    def test_empty_text(self):
        assert links.extract_links_from_text("") == []

    def test_removes_tracking_from_extracted_url(self):
        found = links.extract_links_from_text(
            "Register https://example.org/register?utm_source=newsletter"
        )

        assert "utm_source" not in found[0].url

    def test_unwraps_tracking_wrapper(self):
        found = links.extract_links_from_text(
            "Register https://www.google.com/url?q=https://example.org/register"
        )

        assert any(link.url == "https://example.org/register" for link in found)


class TestExtractLinksFromHtml:

    def test_extracts_anchor_href_and_text(self):
        html = '<a href="https://example.org/register">Register now</a>'

        found = links.extract_links_from_html(html)

        assert found[0].url == "https://example.org/register"
        assert "Register now" in found[0].context

    def test_classification_uses_anchor_text(self):
        html = '<a href="https://example.org/go?x=1">Register</a>'

        found = links.extract_links_from_html(html)

        assert found[0].kind == "registration"

    def test_skips_mailto(self):
        html = '<a href="mailto:someone@example.org">Mail</a>'

        assert links.extract_links_from_html(html) == []

    def test_skips_anchor_without_href(self):
        assert links.extract_links_from_html("<a>No href</a>") == []

    def test_empty_html(self):
        assert links.extract_links_from_html("") == []


class TestExtractLinks:

    def test_deduplicates_html_and_text(self):
        html = '<a href="https://example.org/register">Register</a>'
        text = "Register at https://example.org/register"

        found = links.extract_links(text, html)

        assert len(found) == 1

    def test_preserves_first_appearance_order(self):
        html = (
            '<a href="https://example.org/apply">Apply</a>'
            '<a href="https://example.org/register">Register</a>'
        )

        found = links.extract_links("", html)

        assert [link.url for link in found] == [
            "https://example.org/apply",
            "https://example.org/register",
        ]

    def test_registration_link_found_in_event_body(self):
        found = links.extract_links(sample_event_thread_body())

        assert any(
            link.url.startswith("https://example.org/register") for link in found
        )

    def test_filter_useful_links_keeps_registration_only(self):
        found = links.extract_links(
            "Register https://example.org/register and view https://example.org/page"
        )

        useful = links.filter_useful_links(found)

        assert [link.kind for link in useful] == ["registration"]
