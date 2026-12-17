"""
Multilingual Capability Registry
Defines exact per-stage support for Transcription, Translation,
Cross-Language Voice Cloning (model-level vs runtime-configured),
Standard Synthetic Fallback (male & female voices), and Lip-Sync.
"""
import importlib.util
from typing import Dict, List, Optional, Any
from pydantic import BaseModel
from backend.config import ELEVENLABS_API_KEY


class LanguageCapability(BaseModel):
    code: str
    name: str
    native_name: str
    asr_supported: bool
    translation_supported: bool
    voice_cloning_supported: bool
    xtts_v2_supported: bool = False
    elevenlabs_v2_supported: bool = False
    voice_cloning_engine: Optional[str] = None
    synthetic_fallback_voice: str
    synthetic_fallback_voice_female: Optional[str] = None
    synthetic_fallback_label: str
    lipsync_supported: bool
    end_to_end_cloning: bool
    notes: str


def _is_xtts_runtime_available() -> bool:
    """Checks whether Coqui TTS + PyTorch are importable in the current environment."""
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("TTS") is not None
    )


def get_runtime_cloning_backends() -> Dict[str, bool]:
    """Reports which voice-cloning engines are actually usable right now."""
    return {
        "elevenlabs": bool(ELEVENLABS_API_KEY),
        "xtts_v2": _is_xtts_runtime_available(),
    }


LANGUAGE_REGISTRY: Dict[str, LanguageCapability] = {
    "en": LanguageCapability(
        code="en",
        name="English",
        native_name="English",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="en-US-GuyNeural",
        synthetic_fallback_voice_female="en-US-JennyNeural",
        synthetic_fallback_label="Edge-TTS Neural EN (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for voice cloning; Edge-TTS synthetic fallback if unconfigured."
    ),
    "hi": LanguageCapability(
        code="hi",
        name="Hindi",
        native_name="हिन्दी",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="hi-IN-MadhurNeural",
        synthetic_fallback_voice_female="hi-IN-SwaraNeural",
        synthetic_fallback_label="Edge-TTS Neural HI (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning; Edge-TTS fallback if unconfigured."
    ),
    "es": LanguageCapability(
        code="es",
        name="Spanish",
        native_name="Español",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="es-ES-AlvaroNeural",
        synthetic_fallback_voice_female="es-ES-ElviraNeural",
        synthetic_fallback_label="Edge-TTS Neural ES (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "fr": LanguageCapability(
        code="fr",
        name="French",
        native_name="Français",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="fr-FR-HenriNeural",
        synthetic_fallback_voice_female="fr-FR-YvetteNeural",
        synthetic_fallback_label="Edge-TTS Neural FR (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "de": LanguageCapability(
        code="de",
        name="German",
        native_name="Deutsch",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="de-DE-ChristophNeural",
        synthetic_fallback_voice_female="de-DE-TanjaNeural",
        synthetic_fallback_label="Edge-TTS Neural DE (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "it": LanguageCapability(
        code="it",
        name="Italian",
        native_name="Italiano",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="it-IT-DiegoNeural",
        synthetic_fallback_voice_female="it-IT-ElsaNeural",
        synthetic_fallback_label="Edge-TTS Neural IT (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "pt": LanguageCapability(
        code="pt",
        name="Portuguese",
        native_name="Português",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="pt-BR-AntonioNeural",
        synthetic_fallback_voice_female="pt-BR-FranciscaNeural",
        synthetic_fallback_label="Edge-TTS Neural PT (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "ja": LanguageCapability(
        code="ja",
        name="Japanese",
        native_name="日本語",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="ja-JP-KeitaNeural",
        synthetic_fallback_voice_female="ja-JP-NanamiNeural",
        synthetic_fallback_label="Edge-TTS Neural JA (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "zh": LanguageCapability(
        code="zh",
        name="Chinese (Mandarin)",
        native_name="中文",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="zh-CN-YunxiNeural",
        synthetic_fallback_voice_female="zh-CN-XiaoxiaoNeural",
        synthetic_fallback_label="Edge-TTS Neural ZH (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 (zh-cn) & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "ko": LanguageCapability(
        code="ko",
        name="Korean",
        native_name="한국어",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="ko-KR-InJoonNeural",
        synthetic_fallback_voice_female="ko-KR-SunHiNeural",
        synthetic_fallback_label="Edge-TTS Neural KO (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "ru": LanguageCapability(
        code="ru",
        name="Russian",
        native_name="Русский",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="ru-RU-DmitryNeural",
        synthetic_fallback_voice_female="ru-RU-SvetlanaNeural",
        synthetic_fallback_label="Edge-TTS Neural RU (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for cross-lingual voice cloning."
    ),
    "ar": LanguageCapability(
        code="ar",
        name="Arabic",
        native_name="العربية",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="ar-SA-HamedNeural",
        synthetic_fallback_voice_female="ar-SA-ZariyahNeural",
        synthetic_fallback_label="Edge-TTS Neural AR (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2 for Modern Standard Arabic."
    ),
    "nl": LanguageCapability(
        code="nl",
        name="Dutch",
        native_name="Nederlands",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="nl-NL-MaartenNeural",
        synthetic_fallback_voice_female="nl-NL-ColetteNeural",
        synthetic_fallback_label="Edge-TTS Neural NL (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2."
    ),
    "pl": LanguageCapability(
        code="pl",
        name="Polish",
        native_name="Polski",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="pl-PL-MarekNeural",
        synthetic_fallback_voice_female="pl-PL-ZofiaNeural",
        synthetic_fallback_label="Edge-TTS Neural PL (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2."
    ),
    "tr": LanguageCapability(
        code="tr",
        name="Turkish",
        native_name="Türkçe",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=True,
        xtts_v2_supported=True,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="Coqui XTTS-v2 / ElevenLabs v2",
        synthetic_fallback_voice="tr-TR-AhmetNeural",
        synthetic_fallback_voice_female="tr-TR-EmelNeural",
        synthetic_fallback_label="Edge-TTS Neural TR (Standard Synthetic)",
        lipsync_supported=True,
        end_to_end_cloning=True,
        notes="Supported by XTTS-v2 & ElevenLabs v2."
    ),
    # LANGUAGES WITHOUT XTTS-v2 / ELEVENLABS v2 CROSS-LINGUAL VOICE CLONING (FALLBACK ONLY):
    "te": LanguageCapability(
        code="te",
        name="Telugu",
        native_name="తెలుగు",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=False,
        xtts_v2_supported=False,
        elevenlabs_v2_supported=False,
        voice_cloning_engine=None,
        synthetic_fallback_voice="te-IN-MohanNeural",
        synthetic_fallback_voice_female="te-IN-ShrutiNeural",
        synthetic_fallback_label="Edge-TTS Neural TE (Standard Synthetic Fallback)",
        lipsync_supported=True,
        end_to_end_cloning=False,
        notes="Voice cloning NOT supported in XTTS-v2 or ElevenLabs v2. Requires standard synthetic Edge-TTS voice (does not match source voice)."
    ),
    "ta": LanguageCapability(
        code="ta",
        name="Tamil",
        native_name="தமிழ்",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=False,
        xtts_v2_supported=False,
        elevenlabs_v2_supported=False,
        voice_cloning_engine=None,
        synthetic_fallback_voice="ta-IN-ValluvarNeural",
        synthetic_fallback_voice_female="ta-IN-PallaviNeural",
        synthetic_fallback_label="Edge-TTS Neural TA (Standard Synthetic Fallback)",
        lipsync_supported=True,
        end_to_end_cloning=False,
        notes="Voice cloning NOT supported in XTTS-v2 or ElevenLabs v2. Requires standard synthetic Edge-TTS voice (does not match source voice)."
    ),
    "kn": LanguageCapability(
        code="kn",
        name="Kannada",
        native_name="ಕನ್ನಡ",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=False,
        xtts_v2_supported=False,
        elevenlabs_v2_supported=False,
        voice_cloning_engine=None,
        synthetic_fallback_voice="kn-IN-GaganNeural",
        synthetic_fallback_voice_female="kn-IN-SapnaNeural",
        synthetic_fallback_label="Edge-TTS Neural KN (Standard Synthetic Fallback)",
        lipsync_supported=True,
        end_to_end_cloning=False,
        notes="Voice cloning NOT supported in XTTS-v2 or ElevenLabs v2. Uses standard Kannada synthetic voice (does not preserve original voice)."
    ),
    "sv": LanguageCapability(
        code="sv",
        name="Swedish",
        native_name="Svenska",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=False,
        xtts_v2_supported=False,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="ElevenLabs v2 only (not XTTS-v2)",
        synthetic_fallback_voice="sv-SE-MattiasNeural",
        synthetic_fallback_voice_female="sv-SE-SofieNeural",
        synthetic_fallback_label="Edge-TTS Neural SV (Standard Synthetic Fallback)",
        lipsync_supported=True,
        end_to_end_cloning=False,
        notes="Unsupported by local XTTS-v2 (ElevenLabs v2 only). Standard synthetic Swedish voice if ElevenLabs is unconfigured."
    ),
    "vi": LanguageCapability(
        code="vi",
        name="Vietnamese",
        native_name="Tiếng Việt",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=False,
        xtts_v2_supported=False,
        elevenlabs_v2_supported=False,
        voice_cloning_engine=None,
        synthetic_fallback_voice="vi-VN-NamMinhNeural",
        synthetic_fallback_voice_female="vi-VN-HoaiMyNeural",
        synthetic_fallback_label="Edge-TTS Neural VI (Standard Synthetic Fallback)",
        lipsync_supported=True,
        end_to_end_cloning=False,
        notes="Voice cloning NOT available. Uses standard Vietnamese synthetic voice (does not preserve original voice)."
    ),
    "id": LanguageCapability(
        code="id",
        name="Indonesian",
        native_name="Bahasa Indonesia",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=False,
        xtts_v2_supported=False,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="ElevenLabs v2 only (not XTTS-v2)",
        synthetic_fallback_voice="id-ID-ArdiNeural",
        synthetic_fallback_voice_female="id-ID-GadisNeural",
        synthetic_fallback_label="Edge-TTS Neural ID (Standard Synthetic Fallback)",
        lipsync_supported=True,
        end_to_end_cloning=False,
        notes="Unsupported by local XTTS-v2 (ElevenLabs v2 only). Standard synthetic Indonesian voice if unconfigured."
    ),
    "el": LanguageCapability(
        code="el",
        name="Greek",
        native_name="Ελληνικά",
        asr_supported=True,
        translation_supported=True,
        voice_cloning_supported=False,
        xtts_v2_supported=False,
        elevenlabs_v2_supported=True,
        voice_cloning_engine="ElevenLabs v2 only (not XTTS-v2)",
        synthetic_fallback_voice="el-GR-NestorasNeural",
        synthetic_fallback_voice_female="el-GR-AthinaNeural",
        synthetic_fallback_label="Edge-TTS Neural EL (Standard Synthetic Fallback)",
        lipsync_supported=True,
        end_to_end_cloning=False,
        notes="Unsupported by local XTTS-v2 (ElevenLabs v2 only). Standard synthetic Greek voice if unconfigured."
    ),
}


def get_runtime_voice_cloning_status(target_lang: str) -> Dict[str, Any]:
    """
    Accurately checks whether voice-preserving cloning can actually run right now
    for `target_lang`, considering BOTH language support and runtime availability
    of ELEVENLABS_API_KEY / local Coqui XTTS-v2.
    """
    cap = get_language(target_lang)
    backends = get_runtime_cloning_backends()

    if not cap:
        return {
            "target_lang": target_lang,
            "model_supports_language": False,
            "can_clone_now": False,
            "active_engine": None,
            "reason": f"Language '{target_lang}' is not in the supported language registry."
        }

    if backends["elevenlabs"] and cap.elevenlabs_v2_supported:
        return {
            "target_lang": target_lang,
            "model_supports_language": True,
            "can_clone_now": True,
            "active_engine": "ElevenLabs Multilingual v2 (Instant Voice Cloning)",
            "reason": f"Real speaker timbre cloning available for {cap.name} via ElevenLabs API."
        }

    if backends["xtts_v2"] and cap.xtts_v2_supported:
        return {
            "target_lang": target_lang,
            "model_supports_language": True,
            "can_clone_now": True,
            "active_engine": "Coqui XTTS-v2 (Local Cloned)",
            "reason": f"Real speaker timbre cloning available for {cap.name} via local XTTS-v2."
        }

    # Explain clearly WHY voice cloning cannot preserve the speaker voice right now
    if cap.elevenlabs_v2_supported or cap.xtts_v2_supported:
        if backends["elevenlabs"] and not cap.elevenlabs_v2_supported:
            reason = (
                f"Active ElevenLabs Multilingual v2 backend does not support {cap.name} voice cloning."
            )
        elif backends["xtts_v2"] and not cap.xtts_v2_supported:
            reason = (
                f"Active local Coqui XTTS-v2 backend does not support {cap.name} voice cloning."
            )
        else:
            reason = (
                f"Cross-lingual voice cloning for {cap.name} is supported by {cap.voice_cloning_engine}, "
                "but neither ELEVENLABS_API_KEY nor local Coqui XTTS-v2 (PyTorch + TTS weights) is configured in this environment."
            )
    else:
        reason = (
            f"{cap.name} ({cap.code}) is not supported for cross-language voice cloning by the configured cloning architectures (XTTS-v2 / ElevenLabs v2)."
        )

    return {
        "target_lang": target_lang,
        "model_supports_language": bool(cap.voice_cloning_supported),
        "can_clone_now": False,
        "active_engine": None,
        "reason": reason,
        "fallback_label": cap.synthetic_fallback_label,
    }


def get_language_registry() -> Dict[str, LanguageCapability]:
    return LANGUAGE_REGISTRY


def get_supported_target_languages() -> List[LanguageCapability]:
    return list(LANGUAGE_REGISTRY.values())


def get_language(code: str) -> Optional[LanguageCapability]:
    return LANGUAGE_REGISTRY.get(code.lower())
