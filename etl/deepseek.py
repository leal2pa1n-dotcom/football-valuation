"""
DeepSeek V4 client — LLM-based valuation.

DeepSeek V4 models (`deepseek-v4-pro` / `deepseek-v4-flash`) are served via
the OpenAI-compatible Chat Completions endpoint:
    POST https://api.deepseek.com/v1/chat/completions

The legacy `deepseek-chat` / `deepseek-reasoner` names were deprecated on
2026-07-24 — use `deepseek-v4-flash` / `deepseek-v4-pro` instead.

`deepseek-v4-pro` thinks by default; for structured JSON valuation we disable
thinking (deterministic, faster, avoids reasoning tokens sharing the output
budget) and request JSON mode.

Use case: given a player's rating + profile + stats, ask the LLM for a
market value estimate. This is the "AI valuation" alongside the trained
ML model (see rating/train_model.py).

Set DEEPSEEK_API_KEY (and optionally DEEPSEEK_MODEL / DEEPSEEK_THINKING) in .env.
"""

import json
import re

import httpx

import config

DEEPSEEK_BASE = config.DEEPSEEK_BASE_URL
DEEPSEEK_MODEL = config.DEEPSEEK_MODEL
DEEPSEEK_THINKING = config.DEEPSEEK_THINKING


class DeepSeekClient:
    def __init__(self, api_key: str = None, model: str = None):
        self.api_key = api_key or config.DEEPSEEK_API_KEY
        self.model = model or DEEPSEEK_MODEL
        if not self.api_key:
            raise ValueError("DEEPSEEK_API_KEY missing. Set it in .env")

    def chat(self, messages: list[dict], temperature: float = 0.2,
             max_tokens: int = 2000, retries: int = 3,
             json_mode: bool = False) -> str:
        """Send a chat completion request and return the assistant text."""
        url = f"{DEEPSEEK_BASE}/v1/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        # DeepSeek V4 models think by default. For deterministic structured
        # JSON extraction we disable thinking: faster, cheaper, and avoids
        # reasoning tokens sharing the output budget (which can truncate or
        # empty the JSON). Leave unset only when DEEPSEEK_THINKING is "default".
        if DEEPSEEK_THINKING == "disabled":
            payload["thinking"] = {"type": "disabled"}
        elif DEEPSEEK_THINKING == "enabled":
            payload["thinking"] = {"type": "enabled"}
        # JSON mode forces the model to return valid JSON (the prompt must
        # contain the word "json", which both valuation prompts do).
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        for attempt in range(retries):
            try:
                resp = httpx.post(url, json=payload, headers=headers, timeout=120)
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            except (httpx.TimeoutException, httpx.HTTPError) as e:
                if attempt == retries - 1:
                    raise
                import time
                wait = 3 * (attempt + 1)
                print(f"    [retry] {type(e).__name__}, waiting {wait}s…")
                time.sleep(wait)
        raise RuntimeError("unreachable")

    def estimate_value(self, profile: dict) -> dict:
        """
        Estimate a player's market value (EUR) from a profile dict.

        profile: {name, position, age, rating, dimensions (optional), league}
        Returns {value_eur, reasoning}.
        """
        name = profile.get("name", "unknown player")
        position = profile.get("position", "unknown")
        age = profile.get("age", "unknown")
        rating = profile.get("rating", "unknown")
        dims = profile.get("dimensions") or {}

        dims_str = ", ".join(f"{k}={v}" for k, v in dims.items()) if dims else "n/a"

        system = (
            "You are a football player valuation expert, familiar with Transfermarkt "
            "market values. Estimate a single market value in euros (EUR) based on the "
            "player's profile. Be realistic and concise."
        )
        user = (
            f"Player: {name}\n"
            f"Position: {position}\n"
            f"Age: {age}\n"
            f"Overall rating (0-100): {rating}\n"
            f"Dimension scores (0-100): {dims_str}\n"
            f"League: {profile.get('league', 'Premier League')}\n\n"
            "Reply with a JSON object: {\"value_eur\": <integer>, \"reasoning\": \"<one sentence>\"}"
        )
        content = self.chat([
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ], json_mode=True)

        # try to parse JSON from the response
        m = re.search(r"\{.*\}", content, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                pass
        # fallback: extract a number in millions/euros
        num = re.search(r"(\d+(?:\.\d+)?)\s*(?:million|M|m)", content)
        if num:
            return {"value_eur": int(float(num.group(1)) * 1_000_000), "reasoning": content[:200]}
        return {"value_eur": None, "reasoning": content[:200]}


    def batch_estimate(self, players: list[dict]) -> dict:
        """
        Estimate values for a batch of players in ONE request.
        players: list of {id, name, position, age, rating}.
        Returns {player_id: value_eur}.
        """
        lines = []
        for p in players:
            dims = ", ".join(f"{k}={v}" for k, v in (p.get("dimensions") or {}).items()) or "n/a"
            lines.append(
                f"- id={p['id']} | {p['name']} | {p.get('position','?')} | "
                f"age {p.get('age','?')} | rating {p.get('rating','?')} | dims: {dims}"
            )
        prompt = (
            "You are a football player valuation expert (Transfermarkt-style market values).\n"
            "Estimate a market value (EUR, integer) for EACH player below.\n"
            "Reply with a JSON object mapping id → value_eur, nothing else.\n\n"
            + "\n".join(lines)
        )
        content = self.chat([
            {"role": "system", "content": "You are a concise football valuation expert. Output only JSON."},
            {"role": "user", "content": prompt},
        ], temperature=0.1, max_tokens=4000, json_mode=True)

        m = re.search(r"\{.*\}", content, re.DOTALL)
        if not m:
            return {}
        try:
            raw = json.loads(m.group(0))
        except json.JSONDecodeError:
            return {}
        # normalize keys to int player_id
        result = {}
        for k, v in raw.items():
            try:
                pid = int(k)
                result[pid] = int(v)
            except (ValueError, TypeError):
                continue
        return result


if __name__ == "__main__":
    client = DeepSeekClient()
    result = client.estimate_value({
        "name": "Erling Haaland", "position": "ST", "age": 26,
        "rating": 85.0, "dimensions": {"SCORING": 85, "AERIAL": 70},
        "league": "Premier League",
    })
    print(json.dumps(result, ensure_ascii=False, indent=2))
