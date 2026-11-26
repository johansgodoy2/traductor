class TranslationEngine:
    @staticmethod
    def translate(text, mode="online"):
        if mode == "offline":
            try:
                from argostranslate import translate as argos_translate
                languages = argos_translate.get_installed_languages()
                source = next((x for x in languages if x.code == "en"), None)
                target = next((x for x in languages if x.code == "es"), None)
                if not source or not target:
                    raise RuntimeError(
                        "No está instalado el paquete offline Inglés → Español. "
                        "Consulta README.md para instalarlo."
                    )
                translation = source.get_translation(target)
                return translation.translate(text)
            except ImportError:
                raise RuntimeError(
                    "Falta Argos Translate. Instálalo con: pip install argostranslate"
                )

        try:
            from deep_translator import GoogleTranslator
            return GoogleTranslator(source="auto", target="es").translate(text)
        except Exception as exc:
            raise RuntimeError(
                "Falló la traducción online. Revisa Internet. "
                "También puedes cambiar a modo Offline si instalaste Argos. "
                f"Detalle: {exc}"
            )
