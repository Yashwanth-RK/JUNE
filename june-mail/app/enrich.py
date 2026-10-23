"""
Optional local AI enrichment for June Mail.

Talks to a local Ollama server over its REST API. The enricher is
applied *after* the deterministic pipeline, never inside it, and writes
only to the separate ``ai`` field on a ThreadRecord. Deterministic
fields are never touched.

When Ollama is unreachable or returns garbage the enricher degrades
silently: ``ai`` stays None and the pipeline result is unchanged.

Usage::

    from app.enrich import OllamaEnricher

    enricher = OllamaEnricher()          # reads OLLAMA_* env vars
    enricher.enrich_threads(threads)      # sets thread.ai in place
"""

import json
import os
import re
from datetime import datetime, timezone

from .models import AIFeatures

DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

# Sentinels the model must stay inside.
VALID_SENTIMENTS = {"positive", "neutral", "negative"}
VALID_URGENCIES = {"high", "medium", "low"}

SYSTEM_PROMPT = (
    "You are a mail triage assistant. Given one email thread, reply with "
    "a single JSON object and nothing else. The object must have exactly "
    "these keys:\n"
    '  "sentiment": one of "positive", "neutral", "negative"\n'
    '  "urgency": one of "high", "medium", "low"\n'
    '  "summary": one short sentence (max 20 words)\n'
    '  "topics": array of 1-3 short lowercase topic strings\n'
    '  "action_required": boolean\n'
    "Never include markdown fences or commentary."
)

USER_TEMPLATE = (
    "Subject: {subject}\n"
    "From: {sender}\n"
    "Category: {category}\n"
    "\n"
    "{body}"
)

BODY_CHAR_LIMIT = 2000


class EnrichmentError(Exception):
    """Raised when the Ollama call or response parsing fails."""


class OllamaEnricher:
    """
    Thin client for Ollama's /api/chat endpoint.

    Parameters
    ----------
    host : str
        Base URL of the Ollama server.
    model : str
        Model name to load.
    timeout : float
        Request timeout in seconds.
    session :
        Optional object with a .post(url, json=..., timeout=...) method.
        Injected in tests so nothing here needs a real server.
    """

    def __init__(self, host=DEFAULT_HOST, model=DEFAULT_MODEL,
                 timeout=60.0, session=None):
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._session = session

    # -- low-level ----------------------------------------------------

    def _post(self, url, payload):
        if self._session is not None:
            return self._session.post(url, json=payload, timeout=self.timeout)

        import requests

        return requests.post(url, json=payload, timeout=self.timeout)

    def chat(self, system, user):
        """Send one chat turn and return the raw reply text."""
        url = f"{self.host}/api/chat"

        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }

        response = self._post(url, payload)
        response.raise_for_status()

        data = response.json()

        return data.get("message", {}).get("content", "")

    # -- parsing ------------------------------------------------------

    @staticmethod
    def parse_reply(raw, model=""):
        """
        Extract a validated dict from the model's reply.

        Strips accidental markdown fences and rejects anything that does
        not fit the expected shape, so bad output never becomes state.
        """
        if not raw or not raw.strip():
            raise EnrichmentError("empty reply")

        text = raw.strip()

        # Tolerate ```json ... ``` fences even though format=json is set.
        fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise EnrichmentError(f"reply is not JSON: {exc}") from exc

        if not isinstance(data, dict):
            raise EnrichmentError("reply is not a JSON object")

        sentiment = str(data.get("sentiment", "unknown")).lower()
        if sentiment not in VALID_SENTIMENTS:
            sentiment = "unknown"

        urgency = str(data.get("urgency", "unknown")).lower()
        if urgency not in VALID_URGENCIES:
            urgency = "unknown"

        topics_raw = data.get("topics", [])
        if not isinstance(topics_raw, list):
            topics_raw = [str(topics_raw)]
        topics = [str(t).strip().lower() for t in topics_raw if str(t).strip()][:5]

        action = data.get("action_required")
        if not isinstance(action, bool):
            action = None

        return AIFeatures(
            sentiment=sentiment,
            urgency=urgency,
            summary=str(data.get("summary", ""))[:300],
            topics=topics,
            action_required=action,
            model=model,
        )

    # -- thread-level -------------------------------------------------

    @staticmethod
    def build_user_prompt(thread):
        body = (thread.body or "")[:BODY_CHAR_LIMIT]

        return USER_TEMPLATE.format(
            subject=thread.subject or "(no subject)",
            sender=thread.latest_sender or thread.original_sender or "unknown",
            category=thread.category or "general",
            body=body or "(empty)",
        )

    def enrich_thread(self, thread):
        """
        Enrich one ThreadRecord in place. Returns the AIFeatures set,
        or None when enrichment failed.
        """
        try:
            raw = self.chat(SYSTEM_PROMPT, self.build_user_prompt(thread))
            ai = self.parse_reply(raw, model=self.model)
        except (EnrichmentError, OSError, Exception):
            # Any transport or parse problem leaves the thread untouched.
            return None

        ai.enriched_at = datetime.now(timezone.utc).isoformat()
        thread.ai = ai

        return ai

    def enrich_threads(self, threads):
        """Enrich every thread in the list. Returns how many succeeded."""
        count = 0

        for thread in threads:
            if self.enrich_thread(thread) is not None:
                count += 1

        return count
