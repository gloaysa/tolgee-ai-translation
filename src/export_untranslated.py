import csv
import json
import os
import logging
from typing import Dict, List, Any
from tolgee_client import TolgeeClient
from config import get_settings

# Setup logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def export_untranslated(include_outdated: bool = False):
    """
    1. Get all supported languages from Tolgee
    2. Find untranslated (and optionally outdated) keys for each
    3. Create JSON for Groq
    4. Translate via Groq
    5. Generate CSV results
    """
    try:
        client = TolgeeClient()
        settings = get_settings()

        # 1. Get supported languages
        logger.info("Fetching supported languages...")
        languages_data = client.get_languages()
        languages = [lang["tag"] for lang in languages_data]
        logger.info(f"Supported languages: {languages}")

        # 2. Find untranslated (and outdated) keys
        all_keys: Dict[str, Dict[str, str]] = {}

        target_languages = [tag for tag in languages if tag != settings.base_language]
        logger.info(f"Processing all project target languages: {target_languages}")

        for lang in target_languages:
            lang_keys = {}

            logger.info(f"Fetching untranslated keys for '{lang}'...")
            untranslated = client.get_untranslated_keys(lang)
            for key_name, data in untranslated.items():
                lang_keys[key_name] = data["base_text"]

            if include_outdated:
                logger.info(f"Fetching outdated keys for '{lang}'...")
                outdated = client.get_outdated_keys(lang)
                for key_name, data in outdated.items():
                    if key_name not in lang_keys:
                        lang_keys[key_name] = data["base_text"]

            if lang_keys:
                all_keys[lang] = lang_keys

        # 3. Create JSON for Groq (ready-to-send format)
        output_dir = "exports"
        os.makedirs(output_dir, exist_ok=True)

        json_file = os.path.join(output_dir, "untranslated_keys.json")
        with open(json_file, "w", encoding="utf-8") as f:
            json.dump(all_keys, f, indent=2, ensure_ascii=False)
        logger.info(f"JSON export created: {json_file}")

        # 4. Get translations from Groq
        from groq_translator import GroqTranslator

        translator = GroqTranslator()

        all_results = []
        for lang, items in all_keys.items():
            logger.info(f"Translating {len(items)} keys for '{lang}' using Groq...")
            translations = translator.translate_batch(
                items, settings.base_language, [lang]
            )

            for key, source_text in items.items():
                translated_text = translations.get(key, "ERROR")
                all_results.append(
                    {
                        "key": key,
                        "source_language": settings.base_language,
                        "source_text": source_text,
                        "target_language": lang,
                        "translated_text": translated_text,
                        "status": "translated"
                        if translated_text != "ERROR"
                        else "failed",
                    }
                )

        # 5. Generate CSV with results
        csv_file = os.path.join(output_dir, "translation_results.csv")
        if all_results:
            with open(csv_file, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=[
                        "key",
                        "source_language",
                        "source_text",
                        "target_language",
                        "translated_text",
                        "status",
                    ],
                )
                writer.writeheader()
                writer.writerows(all_results)
            logger.info(f"CSV results created: {csv_file}")
        else:
            logger.info("No keys found - CSV not created.")

        print("\n" + "=" * 50)
        print("✅ Translation & Export complete!")
        print(f"Total processed items: {len(all_results)}")
        print(f"JSON Output: {json_file}")
        print(f"CSV Results: {csv_file}")
        print("=" * 50 + "\n")

    except Exception as e:
        logger.error(f"Export failed: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    export_untranslated(include_outdated=True)
