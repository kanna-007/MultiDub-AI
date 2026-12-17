import logging
import unicodedata
import requests
from backend.modules.translation.base import BaseTranslationAdapter
from backend.modules.translation.fallback import FallbackTranslationAdapter
from backend.config import OPENAI_API_KEY

logger = logging.getLogger(__name__)

# Language code normalization for MyMemory API
MYMEMORY_LANG_MAP = {
    "zh": "zh-CN",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "hi": "hi-IN",
    "ar": "ar-SA",
    "sv": "sv-SE",
    "vi": "vi-VN",
    "el": "el-GR",
    "cs": "cs-CZ",
    "te": "te-IN",
    "kn": "kn-IN",
    "ta": "ta-IN",
    "bn": "bn-IN",
    "mr": "mr-IN",
    "ml": "ml-IN",
}

def _looks_like_garbage(text: str, target_lang: str = "en") -> bool:
    """
    Returns True if >25% of non-whitespace characters are from unexpected scripts
    (e.g. Arabic/Cyrillic/Hangul mixed into a Latin/Indic target translation).
    """
    if not text or not text.strip():
        return True
    non_ws = [c for c in text if not c.isspace()]
    if len(non_ws) == 0:
        return True
    tgt = (target_lang or "en").lower()
    if tgt == "ar":
        return False
    garbage = sum(
        1 for c in non_ws
        if ('\u0600' <= c <= '\u06FF')
        or (tgt not in ('ru',) and '\u0400' <= c <= '\u04FF')
        or (tgt not in ('ko',) and '\uAC00' <= c <= '\uD7AF')
    )
    return garbage / len(non_ws) > 0.25


class DeepTranslatorAdapter(BaseTranslationAdapter):
    def __init__(self):
        self._fallback = FallbackTranslationAdapter()

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        """
        Translates text from source_lang to target_lang.
        Order of preference:
        1. OpenAI LLM Translation (if OPENAI_API_KEY is configured)
        2. MyMemory Translation API (reliable free multilingual REST engine)
        3. GoogleTranslator via deep-translator
        4. Offline dictionary fallback
        """
        if not text or not text.strip():
            return ""

        src = (source_lang or "en").lower()
        tgt = target_lang.lower()

        if src == tgt:
            return text

        # 1. Optional OpenAI Translator for high-context conversational dubbing
        if OPENAI_API_KEY:
            try:
                resp = requests.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [
                            {"role": "system", "content": f"Translate the following spoken transcript from {src} to {tgt} concisely and naturally for video dubbing. Output only the translation."},
                            {"role": "user", "content": text}
                        ]
                    },
                    timeout=10
                )
                if resp.status_code == 200:
                    result = resp.json()["choices"][0]["message"]["content"].strip()
                    if result and not _looks_like_garbage(result, tgt):
                        return result
            except Exception as e:
                logger.warning(f"OpenAI translation failed ({e}); trying MyMemory.")

        # 2. MyMemory Translation Engine
        try:
            mm_src = MYMEMORY_LANG_MAP.get(src, src)
            mm_tgt = MYMEMORY_LANG_MAP.get(tgt, tgt)
            resp = requests.get(
                "https://api.mymemory.translated.net/get",
                params={"q": text, "langpair": f"{mm_src}|{mm_tgt}"},
                timeout=8
            )
            if resp.status_code == 200:
                data = resp.json()
                translated = data.get("responseData", {}).get("translatedText", "")
                if (translated
                        and "PLEASE SELECT TWO DISTINCT LANGUAGES" not in translated.upper()
                        and "MYMEMORY WARNING" not in translated.upper()
                        and not _looks_like_garbage(translated, tgt)):
                    return translated.strip()
        except Exception as e:
            logger.warning(f"MyMemory translation error ({e}); trying GoogleTranslator.")

        # 3. GoogleTranslator via deep-translator
        try:
            from deep_translator import GoogleTranslator
            translated = GoogleTranslator(source=src, target=tgt).translate(text)
            if translated and not _looks_like_garbage(translated, tgt):
                return translated
        except Exception as e:
            logger.warning(f"GoogleTranslator error ({e}); using offline fallback.")

        # 4. Offline Fallback
        return self._fallback.translate(text, source_lang, target_lang)

    def get_name(self) -> str:
        return "Multilingual Translation Engine (MyMemory / Deep-Translator)"
