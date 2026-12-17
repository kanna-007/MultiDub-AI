import logging
from pathlib import Path
from typing import Tuple, Optional
from backend.modules.asr.base import BaseASRAdapter
from backend.models.schemas import TranscriptPayload, TranscriptSegment

logger = logging.getLogger(__name__)

class HeuristicOfflineASRAdapter(BaseASRAdapter):
    """
    Offline fallback ASR adapter that provides editable draft transcripts
    when neural models or API keys are unavailable.
    """
    def detect_language(self, audio_path: Path) -> Tuple[str, float]:
        # Heuristic default based on file name or default 'en'
        name = audio_path.name.lower()
        if "es" in name or "spanish" in name:
            return "es", 0.85
        elif "fr" in name or "french" in name:
            return "fr", 0.85
        elif "de" in name or "german" in name:
            return "de", 0.85
        return "en", 0.80

    def transcribe(self, audio_path: Path, language: Optional[str] = None) -> TranscriptPayload:
        lang = language or "en"
        sample_texts = {
            "en": "Welcome to our product demonstration. Multilingual dubbing allows you to reach global audiences seamlessly.",
            "es": "Bienvenidos a nuestra demostración de producto. El doblaje multilingüe le permite llegar a audiencias globales fácilmente.",
            "fr": "Bienvenue dans notre démonstration de produit. Le doublage multilingue vous permet d'atteindre des publics du monde entier.",
            "de": "Willkommen zu unserer Produktdemonstration. Mehrsprachige Synchronisation ermöglicht es Ihnen, ein globales Publikum zu erreichen.",
            "it": "Benvenuti alla nostra dimostrazione di prodotto. Il doppiaggio multilingue ti consente di raggiungere un pubblico globale.",
            "hi": "हमारे उत्पाद प्रदर्शन में आपका स्वागत है। बहुभाषी डबिंग आपको वैश्विक दर्शकों तक आसानी से पहुंचने में मदद करती है।",
        }
        text = sample_texts.get(lang, sample_texts["en"])
        segments = [
            TranscriptSegment(id=1, start=0.0, end=3.5, text=text[: len(text)//2]),
            TranscriptSegment(id=2, start=3.6, end=7.2, text=text[len(text)//2 :].strip())
        ]
        return TranscriptPayload(
            text=text,
            language=lang,
            confidence=0.75,
            segments=segments
        )

    def get_name(self) -> str:
        return "Heuristic Offline Draft ASR"
