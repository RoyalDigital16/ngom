import logging
import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def translate_segments(
    segments: list[dict],
    source_lang: str,
    target_lang: str,
    provider: str | None = None,
    llm_base_url: str | None = None,
    llm_model: str | None = None,
    api_key: str | None = None,
) -> list[dict]:
    """
    Translate each segment into target_lang using either:
    - 'local': OpenAI-compatible local server (Ollama / vLLM / llama.cpp)
    - 'openai': OpenAI Chat Completions API
    - 'gemini': Google Gemini API
    - 'deepl': DeepL API
    """
    active_provider = (provider or settings.translation_provider).lower().strip()
    logger.info("Translating %d segments (%s -> %s) via provider=%s", len(segments), source_lang, target_lang, active_provider)

    for seg in segments:
        duration = max(0.5, seg["end"] - seg["start"])
        text = seg["original_text"]

        if active_provider == "local":
            translated = _translate_openai_compatible(
                base_url=llm_base_url or settings.local_llm_base_url,
                api_key=api_key or "ollama",
                model=llm_model or settings.local_llm_model,
                text=text,
                source_lang=source_lang,
                target_lang=target_lang,
                duration_sec=duration,
            )
        elif active_provider == "openai":
            key = api_key or settings.openai_api_key
            if not key:
                raise ValueError("OPENAI_API_KEY is not configured.")
            translated = _translate_openai_compatible(
                base_url="https://api.openai.com/v1",
                api_key=key,
                model=llm_model or settings.openai_model,
                text=text,
                source_lang=source_lang,
                target_lang=target_lang,
                duration_sec=duration,
            )
        elif active_provider == "gemini":
            key = api_key or settings.gemini_api_key
            if not key:
                raise ValueError("GEMINI_API_KEY is not configured.")
            translated = _translate_gemini(
                text, source_lang, target_lang, duration, api_key=key, model=llm_model
            )
        elif active_provider == "deepl":
            key = api_key or settings.deepl_api_key
            if not key:
                raise ValueError("DEEPL_API_KEY is not configured.")
            translated = _translate_deepl(text, target_lang, api_key=key)
        else:
            raise ValueError(f"Unsupported translation provider: {active_provider}")

        seg["translated_text"] = translated.strip()

    return segments


def _dubbing_prompt(text: str, source_lang: str, target_lang: str, duration_sec: float) -> str:
    # ~13-15 characters/sec is a natural spoken pace for dubbing
    target_chars = max(12, int(duration_sec * 14))
    return (
        f"You are an expert audiovisual dubbing translator. "
        f"Translate the following spoken line from '{source_lang}' to '{target_lang}'. "
        f"Keep the translation natural, conversational, and concise enough to be spoken in ~{duration_sec:.1f} seconds "
        f"(aim for roughly {target_chars} characters or fewer without losing the core meaning). "
        f"Return ONLY the translated text, with no quotes or explanations.\n\n"
        f"Text: {text}"
    )


def _translate_openai_compatible(
    base_url: str,
    api_key: str,
    model: str,
    text: str,
    source_lang: str,
    target_lang: str,
    duration_sec: float,
) -> str:
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {
        "model": model,
        "temperature": 0.3,
        "messages": [
            {
                "role": "user",
                "content": _dubbing_prompt(text, source_lang, target_lang, duration_sec),
            }
        ],
    }
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


def _translate_gemini(
    text: str,
    source_lang: str,
    target_lang: str,
    duration_sec: float,
    api_key: str | None = None,
    model: str | None = None,
) -> str:
    key = api_key or settings.gemini_api_key
    mdl = model or settings.gemini_model
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{mdl}:generateContent?key={key}"
    )
    payload = {
        "contents": [
            {"parts": [{"text": _dubbing_prompt(text, source_lang, target_lang, duration_sec)}]}
        ],
        "generationConfig": {"temperature": 0.3},
    }
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]


def _translate_deepl(text: str, target_lang: str, api_key: str | None = None) -> str:
    key = api_key or settings.deepl_api_key
    is_free = key.endswith(":fx")
    url = "https://api-free.deepl.com/v2/translate" if is_free else "https://api.deepl.com/v2/translate"
    payload = {
        "text": [text],
        "target_lang": target_lang.upper(),
    }
    headers = {"Authorization": f"DeepL-Auth-Key {key}"}
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data["translations"][0]["text"]
