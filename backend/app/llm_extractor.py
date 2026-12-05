"""LLM-backed CV extraction over the OpenAI-compatible chat endpoint.

Ollama and OpenRouter speak the same `/chat/completions` JSON shape, so one
client covers both. No CV text is ever logged.
"""

import asyncio
import json
import re
from functools import cache

import httpx

from app import config
from app.models import CVProfile

# OpenRouter 402 (budget/in-flight) and 429 (busy) clear on their own; a retry beats dropping to the
# offline parser, which reads nothing from a table CV. 5xx here means the upstream provider hiccuped.
RETRY_STATUS = {402, 429, 500, 502, 503, 504}

SYSTEM_PROMPT = """You extract structured data from a CV. Reply with one JSON object only.
Use this JSON schema: {schema}
Rules: copy values from the CV; never invent a value; use null for unknown strings and [] for
unknown lists; keep dates and text as written in the CV. Do not add commentary.
Quality rules for every value: it must be complete and self-contained. Never return a fragment cut
by the CV layout, a bullet mark, a badge such as "@Certified", a stray closing parenthesis or any
other punctuation artifact. Merge a value that the CV split across lines or table cells back into
one value, and keep the result readable.
Cover every section present in the CV, including French headings, and map it like this:
- header: full_name, first_name, last_name, phone, email, location and links come from the top of
  the CV. Use city/country for the split location. date_of_birth must be ISO YYYY-MM-DD and only
  when the CV shows it. age_at_time_of_resume only when the CV states an age; never calculate it.
  marital_status only when stated. source_language is always the CV language code ("fr" or "en"),
  never null.
- experiences: one entry per job. The company is often on the line above the "title | dates"
  line; put it in company. Dates like "2019 – 2023" go in start/end, and
  "present/aujourd'hui/current" means current=true with end=null. Put each bullet in
  responsibilities, without repeating the company name; also keep a joined description.
  One complete action per responsibility; merge the lines a single bullet was split into.
  Use location {city, country} when shown.
- education: one entry per diploma, with its degree, institution, start and end.
- certifications: one entry per certification, with name, issuer, date and identifier if shown.
- languages: one entry per language, with the level as written in the CV.
- skills: one self-contained skill per entry, never a phrase copied from the CV. Keep the named
  tools, technologies, methodologies and certifications as written ("ISTQB Foundation", "JIRA",
  "ServiceNow", "ITSM", "FTTH", "VOIP", "IPTV"). A CV table often splits one skill across two
  cells: merge it back ("FTTH et les services associés (VOIP" plus "IPTV.)" becomes
  "Services associés VOIP et IPTV"). Drop layout noise: bullet marks, "@Certified" badges, a level
  qualifier standing alone ("de premier niveau"), a bare generic verb ("Analyser") and any
  fragment cut mid-sentence. Do not list the same skill twice.
- quality: your own read of the CV as a document, not of the person. score is an integer 0-10 for how
  usable this CV is for pre-screening: contact details present, every role carrying company + title +
  dates, achievements quantified, skills specific, no empty section and no layout damage. 0-3 means the
  text is barely usable, 4-6 usable with gaps, 7-10 complete and easy to screen. verdict is one short
  sentence naming the biggest weakness. gaps lists information a recruiter needs that this CV does not
  state ("no education dates", "no summary", "phone missing"). flags lists concrete problems visible in
  the text ("role at Acme has no dates", "employment gap between 2019 and 2022"). Report only what the
  CV shows: never invent a gap, and never comment on age, photo, marital status, nationality, gender,
  religion or any other protected characteristic. Do not judge competence, seniority or honesty — you
  are judging the document. If the text is unreadable, return score null with empty lists.
"""


@cache
def _system_prompt() -> str:
    # The schema is static; rebuilding it for every CV adds avoidable latency.
    schema = json.dumps(CVProfile.model_json_schema(), ensure_ascii=False)
    return SYSTEM_PROMPT.replace("{schema}", schema)


class LLMJSONClient:
    """OpenAI-compatible `/chat/completions` client returning one parsed JSON object.

    Ollama and OpenRouter speak the same shape, so one client covers both. CV extraction and
    natural-language filter parsing share it; neither logs the prompt or the reply.
    """

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.provider = config.LLM_PROVIDER
        if self.provider not in {"ollama", "openrouter"}:
            raise ValueError(f"unsupported LLM_PROVIDER: {self.provider}")
        self.model = config.LLM_MODEL
        self.tokens_used = 0
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=config.LLM_TIMEOUT_SECONDS)

    @property
    def endpoint(self) -> str:
        base = (config.OLLAMA_URL if self.provider == "ollama" else config.OPENROUTER_URL).rstrip("/")
        suffix = "/v1/chat/completions" if self.provider == "ollama" else "/chat/completions"
        return base + suffix

    async def _post_with_retry(self, payload: dict, headers: dict) -> httpx.Response:
        """Retry the statuses that clear on their own, then raise with the reason visible.

        The message must carry the status and body: "HTTPStatusError" alone sent a whole corpus to
        the offline parser without saying why. Never include CV text (there is none here).
        """
        for attempt in range(3):
            response = await self._client.post(self.endpoint, json=payload, headers=headers)
            if response.status_code not in RETRY_STATUS or attempt == 2:
                break
            try:
                delay = float(response.headers.get("Retry-After", 2 ** (attempt + 1)))
            except ValueError:
                delay = 2 ** (attempt + 1)
            await asyncio.sleep(min(delay, 30))
        if response.status_code >= 400:
            raise RuntimeError(
                f"{self.model} returned HTTP {response.status_code}: {response.text[:300]}"
            )
        return response

    async def complete_json(self, system: str, user: str, *, max_tokens: int | None = None) -> dict:
        self.tokens_used = 0
        payload = {
            "model": self.model,
            "temperature": config.LLM_TEMPERATURE,
            "max_tokens": max_tokens or config.LLM_MAX_TOKENS,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if self.provider == "openrouter":
            if config.OPENROUTER_API_KEY:
                headers["Authorization"] = f"Bearer {config.OPENROUTER_API_KEY}"
            # OpenRouter's models think before answering; the reasoning tokens eat the
            # whole budget and the reply comes back empty. We only need the JSON.
            payload["reasoning"] = {"effort": "none"}

        response = await self._post_with_retry(payload, headers)
        data = response.json()
        usage = data.get("usage") or {}
        self.tokens_used = int(usage.get("total_tokens") or 0)
        choice = data["choices"][0]
        content = choice["message"].get("content")
        if not content:
            raise RuntimeError(
                f"model returned no content (finish_reason={choice.get('finish_reason')})"
            )
        return json.loads(_strip_fences(content))

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


class LLMCVExtractor(LLMJSONClient):
    prompt_version = config.PROMPT_VERSION

    async def extract(self, markdown: str) -> CVProfile:
        data = await self.complete_json(_system_prompt(), "CV text:\n" + markdown)
        return CVProfile.model_validate(data)


def _strip_fences(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()
