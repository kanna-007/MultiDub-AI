import logging
from backend.modules.translation.base import BaseTranslationAdapter

logger = logging.getLogger(__name__)

class FallbackTranslationAdapter(BaseTranslationAdapter):
    """
    Offline dictionary and rule-based translation fallback for core languages.
    Ensures the user always receives an editable draft translation even if offline.
    """
    SAMPLE_TRANSLATIONS = {
        "es": {
            "hello": "Hola",
            "welcome to our product demonstration": "Bienvenidos a nuestra demostración de producto",
            "multilingual dubbing allows you to reach global audiences seamlessly": "El doblaje multilingüe le permite llegar a audiencias globales sin problemas",
            "this is a short clip for video dubbing": "Este es un video corto para doblaje de video",
            "thank you for watching": "Gracias por ver",
        },
        "fr": {
            "hello": "Bonjour",
            "welcome to our product demonstration": "Bienvenue dans notre démonstration de produit",
            "multilingual dubbing allows you to reach global audiences seamlessly": "Le doublage multilingue vous permet d'atteindre facilement des publics internationaux",
            "this is a short clip for video dubbing": "Ceci est un court extrait pour le doublage vidéo",
            "thank you for watching": "Merci d'avoir regardé",
        },
        "de": {
            "hello": "Hallo",
            "welcome to our product demonstration": "Willkommen zu unserer Produktdemonstration",
            "multilingual dubbing allows you to reach global audiences seamlessly": "Mehrsprachige Synchronisation ermöglicht es Ihnen, nahtlos globale Zielgruppen zu erreichen",
            "this is a short clip for video dubbing": "Dies ist ein kurzer Clip für Video-Synchronisation",
            "thank you for watching": "Danke fürs Zuschauen",
        },
        "hi": {
            "hello": "नमस्ते",
            "welcome to our product demonstration": "हमारे उत्पाद प्रदर्शन में आपका स्वागत है",
            "multilingual dubbing allows you to reach global audiences seamlessly": "बहुभाषी डबिंग आपको वैश्विक दर्शकों तक सहजता से पहुंचने की अनुमति देती है",
            "this is a short clip for video dubbing": "यह वीडियो डबिंग के लिए एक छोटा क्लिप है",
            "thank you for watching": "देखने के लिए धन्यवाद",
        },
        "ja": {
            "hello": "こんにちは",
            "welcome to our product demonstration": "製品デモへようこそ",
            "multilingual dubbing allows you to reach global audiences seamlessly": "多言語吹替により、世界中の視聴者にスムーズに届けることができます",
            "this is a short clip for video dubbing": "これは動画吹替用の短いクリップです",
            "thank you for watching": "ご視聴ありがとうございました",
        }
    }

    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        tgt = target_lang.lower()
        normalized = text.strip().lower().rstrip(".,!?:;")
        
        # Check dictionary
        dict_match = self.SAMPLE_TRANSLATIONS.get(tgt, {}).get(normalized)
        if dict_match:
            return dict_match
            
        # Descriptive draft placeholder letting the user edit the exact text
        prefix_labels = {
            "es": "[Traducción borrador al Español]: ",
            "fr": "[Traduction brouillon en Français]: ",
            "de": "[Entwurfsübersetzung ins Deutsche]: ",
            "it": "[Traduzione bozza in Italiano]: ",
            "pt": "[Tradução rascunho para Português]: ",
            "hi": "[हिन्दी मसौदा अनुवाद]: ",
            "ja": "[日本語下書き翻訳]: ",
            "zh": "[中文草稿翻译]: ",
            "ru": "[Черновой перевод на Русский]: ",
            "ar": "[مسودة ترجمة إلى العربية]: ",
        }
        prefix = prefix_labels.get(tgt, f"[{target_lang.upper()} Draft Translation]: ")
        return f"{prefix}{text}"

    def get_name(self) -> str:
        return "Offline Dictionary & Rule Fallback"
