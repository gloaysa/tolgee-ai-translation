"""
Translation automation service.

This module orchestrates the entire translation workflow:
1. Fetch supported languages (if not specified)
2. Fetch untranslated and outdated keys from Tolgee for each target language
3. Batch the keys and send them to Groq AI for translation
4. Upload the results back to Tolgee
5. Tag the keys for review
6. Generate translation reports (CSV/Markdown)
"""

import csv
import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Tuple

from tqdm import tqdm

from config import get_settings
from groq_translator import GroqTranslator
from tolgee_client import TolgeeClient

logger = logging.getLogger(__name__)


class TranslationService:
    """Service for automating translation workflows."""

    def __init__(self):
        """Initialize translation service with API clients."""
        self.settings = get_settings()
        self.tolgee = TolgeeClient()
        self.groq = GroqTranslator()

    def _chunk_dict(self, data: Dict, chunk_size: int) -> List[Dict]:
        """
        Helper: Split a dictionary into smaller chunks.

        Used to respect API rate limits and context window sizes when sending data to Groq.

        Args:
            data: Dictionary to split
            chunk_size: Maximum items per chunk

        Returns:
            List of dictionary chunks
        """
        items = list(data.items())
        chunks = []

        for i in range(0, len(items), chunk_size):
            chunk = dict(items[i : i + chunk_size])
            chunks.append(chunk)

        return chunks

    def _translate_keys_streaming(
        self, target_language: str, key_generator, desc: str
    ) -> Tuple[int, int, List[Dict]]:
        """
        Shared streaming translation logic used by both missing and outdated passes.

        Fetches a batch from the given key generator, translates it immediately,
        and uploads it. This allows for interleaving IO and translation.

        Args:
            target_language: Target language code (e.g., 'es')
            key_generator: Generator yielding (batch, total_elements) tuples
            desc: Progress bar description prefix

        Returns:
            Tuple: (count_translated, count_total, list_of_results)
        """
        all_translations = {}
        translated_key_ids = []
        total_count = 0
        pbar = None

        try:
            for batch_index, (batch, total_elements) in enumerate(key_generator, 1):
                if pbar is None:
                    total_count = total_elements
                    logger.info(f"Found {total_count} keys to translate ({desc})")
                    pbar = tqdm(
                        total=total_count,
                        desc=f"{desc} {target_language}",
                        unit="key",
                    )
                else:
                    pbar.total = pbar.n + total_elements - total_count
                    total_count = total_elements

                logger.info(f"Processing batch {batch_index} (size: {len(batch)})")

                try:
                    groq_input = {
                        name: data["base_text"] for name, data in batch.items()
                    }

                    all_chunk_translations = {}
                    for chunk in self._chunk_dict(groq_input, self.settings.batch_size):
                        chunk_translations = self.groq.translate_batch(
                            chunk, self.settings.base_language, [target_language]
                        )
                        translations = chunk_translations.get(target_language, {})
                        all_chunk_translations.update(translations)

                    all_translations.update(all_chunk_translations)

                    upload_payload = []
                    batch_ids = []

                    for key_name, translated_text in all_chunk_translations.items():
                        if key_name in batch:
                            key_id = batch[key_name]["id"]

                            upload_payload.append(
                                {"name": key_name, "text": translated_text}
                            )
                            batch_ids.append(key_id)

                    translated_key_ids.extend(batch_ids)

                    self.tolgee.upload_translations(target_language, upload_payload)

                    pbar.update(len(batch))

                except Exception as e:
                    logger.error(f"Failed to process batch {batch_index}: {e}")
                    pbar.update(len(batch))
                    continue

        finally:
            if pbar:
                pbar.close()

        if translated_key_ids:
            try:
                logger.info(
                    f"Adding '{self.settings.review_label}' label to {len(translated_key_ids)} keys"
                )
                self.tolgee.add_label_to_keys(
                    translated_key_ids, self.settings.review_label
                )
            except Exception as e:
                logger.error(f"Failed to add review labels: {e}")

        logger.info(
            f"{desc} complete for {target_language}: {len(all_translations)}/{total_count} keys"
        )

        results = []
        for key, text in all_translations.items():
            results.append(
                {
                    "key": key,
                    "target_language": target_language,
                    "translated_text": text,
                    "source_text": "N/A (Streaming Mode)",
                }
            )

        return len(all_translations), total_count, results

    def translate_language(
        self, target_language: str, mode: str = "all"
    ) -> Tuple[int, int, List[Dict]]:
        """
        Translate keys for a specific language. Supports two passes:
        - missing: keys with no translation in the target language
        - outdated: keys where base text changed after translation

        Args:
            target_language: Target language code (e.g., 'es')
            mode: 'all' (both passes), 'missing' (untranslated only),
                  'outdated' (stale only)

        Returns:
            Tuple: (count_translated, count_total, list_of_results)
        """
        logger.info(
            f"Starting streaming translation for language: {target_language} (mode={mode})"
        )

        all_results = []
        all_translations = {}
        total_translated = 0
        total_count = 0

        if mode in ("missing", "all"):
            gen = self.tolgee.get_untranslated_keys_chunked(
                target_language, consume=True
            )
            tr, tc, res = self._translate_keys_streaming(
                target_language, gen, "Missing"
            )
            total_translated += tr
            total_count += tc
            all_results.extend(res)

        if mode in ("outdated", "all"):
            gen = self.tolgee.get_outdated_keys_chunked(target_language, consume=True)
            tr, tc, res = self._translate_keys_streaming(
                target_language, gen, "Outdated"
            )
            total_translated += tr
            total_count += tc
            all_results.extend(res)

        return total_translated, total_count, all_results

    def translate_all_languages(self, mode: str = "all") -> Dict[str, Tuple[int, int]]:
        """
        Orchestration: Translate keys for ALL supported target languages.

        1. Fetch supported languages from Tolgee
        2. Iterate over each language and run `translate_language`
        3. Generate global reports

        Args:
            mode: 'all', 'missing', or 'outdated'

        Returns:
            Dictionary mapping language codes to (translated, total) stats
        """
        logger.info("Fetching supported languages from Tolgee...")
        try:
            languages_data = self.tolgee.get_languages()
            target_languages = [
                lang["tag"]
                for lang in languages_data
                if lang["tag"] != self.settings.base_language
            ]
            logger.info(f"Found target languages: {target_languages}")
        except Exception as e:
            logger.error(f"Failed to fetch languages: {e}")
            target_languages = self.settings.get_target_languages_list()
            logger.warning(f"Falling back to configured languages: {target_languages}")

        logger.info(
            f"Starting translation for languages: {', '.join(target_languages)} (mode={mode})"
        )

        summary_stats = {}
        all_results = []

        for language in target_languages:
            print(f"\n{'=' * 60}")
            print(f"Processing language: {language.upper()}")
            print(f"{'=' * 60}\n")

            try:
                translated, total, results = self.translate_language(language, mode)
                summary_stats[language] = (translated, total)
                all_results.extend(results)
            except Exception as e:
                logger.error(f"Failed to translate {language}: {e}")
                summary_stats[language] = (0, 0)

        if all_results:
            self._generate_reports(all_results)

        return summary_stats

    def _generate_reports(self, results: List[Dict[str, Any]]) -> None:
        """
        Generate CSV and Markdown reports for the completed translations.

        Args:
            results: List of translation result dictionaries
        """
        output_dir = "reports"
        os.makedirs(output_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # CSV Report
        csv_file = os.path.join(output_dir, f"translation_report_{timestamp}.csv")
        try:
            with open(csv_file, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(
                    f,
                    fieldnames=[
                        "key",
                        "source_text",
                        "target_language",
                        "translated_text",
                    ],
                )
                writer.writeheader()
                writer.writerows(results)
            logger.info(f"CSV report generated: {csv_file}")
        except Exception as e:
            logger.error(f"Failed to generate CSV report: {e}")

        # Markdown Report
        md_file = os.path.join(output_dir, f"translation_report_{timestamp}.md")
        try:
            with open(md_file, "w", encoding="utf-8") as f:
                f.write(f"# Translation Report - {timestamp}\n\n")
                f.write(f"**Total Translations:** {len(results)}\n\n")
                f.write("| Key | Target Lang | Source | Translated |\n")
                f.write("|---|---|---|---|\n")
                for item in results:
                    # Truncate long text for table readability
                    source = item["source_text"].replace("\n", " ")[:50]
                    trans = item["translated_text"].replace("\n", " ")[:50]
                    f.write(
                        f"| {item['key']} | {item['target_language']} | {source} | {trans} |\n"
                    )
            logger.info(f"Markdown report generated: {md_file}")
        except Exception as e:
            logger.error(f"Failed to generate Markdown report: {e}")

    def get_translation_stats(self) -> Dict[str, Dict[str, Any]]:
        """
        Get statistics on untranslated and outdated keys.

        Prioritizes languages defined in settings. If none are provided,
        dynamically fetches all available languages from Tolgee.

        Returns:
            Dictionary with stats per language
        """
        target_languages = self.settings.get_target_languages_list()

        if not target_languages:
            logger.info("No target languages configured. Fetching from Tolgee API...")
            try:
                languages_data = self.tolgee.get_languages()
                target_languages = [
                    lang["tag"]
                    for lang in languages_data
                    if lang["tag"] != self.settings.base_language
                ]
                logger.info(f"Dynamically found target languages: {target_languages}")
            except Exception as e:
                logger.error(f"Failed to fetch languages from Tolgee: {e}")
                return {}
        else:
            logger.info(f"Using configured target languages: {target_languages}")

        stats = {}

        for language in target_languages:
            untranslated = self.tolgee.get_untranslated_keys(language)
            outdated = self.tolgee.get_outdated_keys(language)
            stats[language] = {
                "untranslated_count": len(untranslated),
                "outdated_count": len(outdated),
                "sample_keys": list(untranslated.keys())[:5],
                "sample_outdated": list(outdated.keys())[:5],
            }

        return stats

    def test_connections(self) -> bool:
        """
        Test connections to both Tolgee and Groq APIs.

        Returns:
            True if both connections successful
        """
        print("Testing Tolgee connection...")
        tolgee_ok = self.tolgee.test_connection()

        print("Testing Groq connection...")
        groq_ok = self.groq.test_connection()

        if tolgee_ok and groq_ok:
            print("✅ All connections successful!")
            return True
        else:
            if not tolgee_ok:
                print("❌ Tolgee connection failed")
            if not groq_ok:
                print("❌ Groq connection failed")
            return False
