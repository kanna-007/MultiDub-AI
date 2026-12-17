from abc import ABC, abstractmethod

class BaseTranslationAdapter(ABC):
    @abstractmethod
    def translate(self, text: str, source_lang: str, target_lang: str) -> str:
        """Translates text from source_lang to target_lang."""
        pass

    @abstractmethod
    def get_name(self) -> str:
        """Returns the translator name."""
        pass
