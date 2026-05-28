"""
Tolgee API client for managing translations and keys.

This module provides a wrapper around the Tolgee REST API for:
- Fetching translation keys (with pagination support)
- Uploading translations
- Managing labels
- Fetching supported languages
"""

import logging
import json
import time
import requests
from typing import Dict, List, Optional, Any
from tenacity import (
    retry,
    Retrying,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from config import get_settings

logger = logging.getLogger(__name__)


class TolgeeAPIError(Exception):
    """Custom exception for Tolgee API errors."""

    pass


class TolgeeClient:
    """Client for interacting with Tolgee API."""

    _last_request_time: float = 0.0

    def __init__(self):
        """
        Initialize the Tolgee client.

        Loads configuration from settings and sets up the requests session
        with the API key header.
        """
        self.settings = get_settings()
        self.base_url = self.settings.tolgee_api_url.rstrip("/")
        self.api_key = self.settings.tolgee_api_key
        self.project_id = self.settings.tolgee_project_id

        # Configure session with authentication headers
        self.session = requests.Session()
        self.session.headers.update(
            {"X-API-Key": self.api_key, "Content-Type": "application/json"}
        )

        # Caching
        self._languages_cache: Optional[tuple[float, List[Dict[str, Any]]]] = None

    def _rate_limit(self) -> None:
        min_interval = 1.0 / self.settings.tolgee_requests_per_second
        now = time.monotonic()
        elapsed = now - self.__class__._last_request_time
        if elapsed < min_interval:
            sleep_time = min_interval - elapsed
            logger.debug(f"Rate limiting: sleeping {sleep_time:.3f}s")
            time.sleep(sleep_time)
        self.__class__._last_request_time = time.monotonic()

    def _log_retry(self, retry_state) -> None:
        logger.warning(
            f"Retry {retry_state.attempt_number}/{self.settings.max_retries} "
            f"after error: {retry_state.outcome.exception()}"
        )

    def _make_request(self, method: str, endpoint: str, **kwargs) -> requests.Response:
        for attempt in Retrying(
            stop=stop_after_attempt(self.settings.max_retries),
            wait=wait_exponential(multiplier=1, min=2, max=10),
            retry=retry_if_exception_type(TolgeeAPIError),
            before_sleep=self._log_retry,
        ):
            with attempt:
                self._rate_limit()

                url = f"{self.base_url}{endpoint}"

                logger.debug(f"API Request: {method} {url}")
                if "json" in kwargs:
                    payload_str = json.dumps(kwargs["json"])
                    logger.debug(f"Payload head: {payload_str[:200]}...")

                try:
                    response = self.session.request(method, url, **kwargs)
                    response.raise_for_status()

                    logger.debug(
                        f"API Response: {response.status_code} "
                        f"(Size: {len(response.content)} bytes)"
                    )

                    content_type = response.headers.get("Content-Type", "")
                    if response.content and (
                        "json" in content_type or "text" in content_type
                    ):
                        logger.debug(f"Response Body: {response.text}")
                    return response

                except requests.exceptions.HTTPError as e:
                    error_msg = f"Tolgee API error: {e}"
                    if e.response is not None:
                        if e.response.status_code == 429:
                            retry_after = int(e.response.headers.get("Retry-After", 5))
                            logger.warning(
                                f"Rate limited (429). Waiting {retry_after}s."
                            )
                            time.sleep(retry_after)
                        try:
                            error_data = e.response.json()
                            error_msg = f"Tolgee API error: {error_data}"
                        except Exception:
                            error_msg = f"Tolgee API error: {e.response.text}"
                    logger.error(error_msg)
                    raise TolgeeAPIError(error_msg) from e
                except requests.exceptions.RequestException as e:
                    error_msg = f"Request failed: {e}"
                    logger.error(error_msg)
                    raise TolgeeAPIError(error_msg) from e

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(requests.exceptions.RequestException),
    )
    def get_keys(
        self, languages: Optional[List[str]] = None, filter_untranslated: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Fetch ALL translation keys from Tolgee, handling pagination automatically.

        Args:
            languages: List of language codes to include in the response.
            filter_untranslated: If True, only fetch keys that are untranslated in ANY of the requested languages.

        Returns:
            List of key objects with their translations.
        """
        params = {
            "size": self.settings.tolgee_page_size,
            "page": 0,
        }

        if languages:
            params["languages"] = ",".join(languages)

        if filter_untranslated:
            params["filterUntranslatedAny"] = "true"

        endpoint = f"/v2/projects/{self.project_id}/translations"

        all_keys = []
        logger.info(
            f"Fetching keys from Tolgee (filter_untranslated: {filter_untranslated})"
        )

        while True:
            # Fetch current page
            response = self._make_request("GET", endpoint, params=params)
            data = response.json()

            # Extract keys from response
            keys = data.get("_embedded", {}).get("keys", [])
            if not keys:
                break

            all_keys.extend(keys)
            logger.debug(f"Fetched page {params['page']}, got {len(keys)} keys")

            # Check pagination meta-data to see if we need to continue
            page_info = data.get("page", {})
            total_pages = page_info.get("totalPages", 1)
            current_page = page_info.get("number", 0)

            # If we've reached the last page, stop
            if current_page >= total_pages - 1:
                break

            # Prepare for next page
            params["page"] += 1

        logger.info(f"Fetched total of {len(all_keys)} keys from Tolgee")
        return all_keys

    def get_untranslated_keys_chunked(self, language: str, consume: bool = False):
        """
        Generator that yields batches of untranslated keys as they are fetched.

        Args:
            language: Target language code
            consume: If True, optimized for a changing list (keys becoming translated).
                     Will try to stay on page 0 to catch keys shifting up.

        Yields:
            Tuple[Dict, int]: (batch_of_keys, total_count)
            batch_of_keys: Dict mapping key_name -> {'id': id, 'base_text': text}
            total_count: Total number of untranslated keys (from metadata)
        """
        base_lang = self.settings.base_language

        params = {
            "size": self.settings.tolgee_page_size,
            "page": 0,
            "languages": f"{base_lang},{language}",
            "filterUntranslatedAny": "true",
            "sort": "keyId,asc",
        }

        endpoint = f"/v2/projects/{self.project_id}/translations"

        logger.info(
            f"Streaming untranslated keys for {language} (consume={consume})..."
        )

        seen_ids = set()

        while True:
            response = self._make_request("GET", endpoint, params=params)
            data = response.json()

            keys = data.get("_embedded", {}).get("keys", [])
            page_info = data.get("page", {})
            total_elements = page_info.get("totalElements", 0)
            total_pages = page_info.get("totalPages", 1)

            if not keys:
                break

            # Process current batch
            batch_untranslated = {}
            batch_ids = []

            for key_obj in keys:
                key_name = key_obj.get("keyName")
                key_id = key_obj.get("keyId")
                batch_ids.append(key_id)

                translations = key_obj.get("translations", {})

                base_translation = translations.get(base_lang, {})
                target_translation = translations.get(language, {})

                base_value = base_translation.get("text")

                if base_value and target_translation.get("state") == "UNTRANSLATED":
                    batch_untranslated[key_name] = {
                        "id": key_id,
                        "base_text": base_value,
                    }

            if batch_untranslated:
                yield batch_untranslated, total_elements

            # Pagination Logic
            if consume:
                is_stuck = all(kid in seen_ids for kid in batch_ids)

                if is_stuck:
                    logger.debug("Page stuck on previously seen keys. Advancing page.")
                    params["page"] += 1

                if params["page"] >= total_pages:
                    break
            else:
                # Standard pagination (read-only mode)
                current_page = page_info.get("number", 0)
                if current_page >= total_pages - 1:
                    break
                params["page"] += 1

            seen_ids.update(batch_ids)

    def get_outdated_keys_chunked(self, language: str, consume: bool = False):
        """
        Generator that yields batches of outdated (stale) keys as they are fetched.

        An outdated translation is one where the base language text has changed
        since the translation was last updated.

        Args:
            language: Target language code
            consume: If True, optimized for a changing list (keys becoming updated).
                     Will try to stay on page 0 to catch keys shifting up.

        Yields:
            Tuple[Dict, int]: (batch_of_keys, total_count)
            batch_of_keys: Dict mapping key_name -> {'id': id, 'base_text': text}
            total_count: Total number of outdated keys (from metadata)
        """
        base_lang = self.settings.base_language

        params = {
            "size": self.settings.tolgee_page_size,
            "page": 0,
            "languages": f"{base_lang},{language}",
            "filterOutdatedLanguage": language,
            "sort": "keyId,asc",
        }

        endpoint = f"/v2/projects/{self.project_id}/translations"

        logger.info(f"Streaming outdated keys for {language} (consume={consume})...")

        seen_ids = set()

        while True:
            response = self._make_request("GET", endpoint, params=params)
            data = response.json()

            keys = data.get("_embedded", {}).get("keys", [])
            page_info = data.get("page", {})
            total_elements = page_info.get("totalElements", 0)
            total_pages = page_info.get("totalPages", 1)

            if not keys:
                break

            batch_outdated = {}
            batch_ids = []

            for key_obj in keys:
                key_name = key_obj.get("keyName")
                key_id = key_obj.get("keyId")
                batch_ids.append(key_id)

                translations = key_obj.get("translations", {})

                base_translation = translations.get(base_lang, {})
                target_translation = translations.get(language, {})

                base_value = base_translation.get("text")

                if base_value and target_translation.get("outdated"):
                    batch_outdated[key_name] = {"id": key_id, "base_text": base_value}

            if batch_outdated:
                yield batch_outdated, total_elements

            if consume:
                is_stuck = all(kid in seen_ids for kid in batch_ids)

                if is_stuck:
                    logger.debug("Page stuck on previously seen keys. Advancing page.")
                    params["page"] += 1

                if params["page"] >= total_pages:
                    break
            else:
                current_page = page_info.get("number", 0)
                if current_page >= total_pages - 1:
                    break
                params["page"] += 1

            seen_ids.update(batch_ids)

    def get_untranslated_keys(self, language: str) -> Dict[str, Dict[str, Any]]:
        """
        Backward compatibility wrapper: returns ALL untranslated keys as a single dict.
        """
        all_untranslated = {}
        for batch, _ in self.get_untranslated_keys_chunked(language):
            all_untranslated.update(batch)
        return all_untranslated

    def get_outdated_keys(self, language: str) -> Dict[str, Dict[str, Any]]:
        """
        Convenience wrapper: returns ALL outdated keys as a single dict.
        """
        all_outdated = {}
        for batch, _ in self.get_outdated_keys_chunked(language):
            all_outdated.update(batch)
        return all_outdated

    def upload_translations(
        self, language: str, translations: List[Dict[str, Any]]
    ) -> None:
        """
        Uploads translations to Tolgee key by key.

        Uses individual POST per key (with PUT fallback) since Tolgee's API
        does not support batch uploads. Rate limiting in _make_request
        prevents overwhelming the server.

        Args:
            language: The target language code
            translations: List of dicts, each containing {'name': key_name, 'text': translated_text}
        """
        if not translations:
            logger.info("No translations to upload")
            return

        logger.info(f"Uploading {len(translations)} translations for {language}")

        endpoint = f"/v2/projects/{self.project_id}/translations"

        for item in translations:
            key_name = item["name"]
            payload = {
                "key": key_name,
                "translations": {language: item["text"]},
            }
            try:
                self._make_request("POST", endpoint, json=payload)
            except TolgeeAPIError:
                logger.info(f"POST failed for {key_name}, trying PUT...")
                try:
                    self._make_request("PUT", endpoint, json=payload)
                except Exception as put_error:
                    logger.error(
                        f"Failed to upload translation for key '{key_name}': {put_error}"
                    )

        logger.info(f"Finished uploading translations for {language}")

    def add_label_to_keys(self, key_ids: List[int], label: str) -> None:
        """
        Adds a tag/label to a list of keys (by ID) to mark them for review.

        Uses per-key requests since Tolgee lacks a batch tagging endpoint.
        Rate limiting in _make_request prevents overwhelming the server.

        Args:
            key_ids: List of key IDs (integers)
            label: The label string (e.g. 'ai-review')
        """
        if not key_ids:
            logger.info("No keys to label")
            return

        logger.info(f"Adding label '{label}' to {len(key_ids)} keys")

        for key_id in key_ids:
            endpoint = f"/v2/projects/{self.project_id}/keys/{key_id}/tags"
            payload = {"name": label}

            try:
                self._make_request("PUT", endpoint, json=payload)
            except Exception as e:
                logger.error(f"Failed to tag key ID {key_id}: {e}")

        logger.info(f"Finished labeling keys")

    def get_languages(self) -> List[Dict[str, Any]]:
        """
        Get list of all languages configured in the Tolgee project.

        Results are cached for 5 minutes since languages rarely change.

        Returns:
            List of language objects, each containing 'tag', 'name', etc.
        """
        now = time.monotonic()
        if self._languages_cache is not None:
            cached_time, cached_data = self._languages_cache
            if now - cached_time < 300:
                logger.debug("Using cached languages list")
                return cached_data

        endpoint = f"/v2/projects/{self.project_id}/languages"
        response = self._make_request("GET", endpoint)

        data = response.json()
        languages = data.get("_embedded", {}).get("languages", [])

        self._languages_cache = (now, languages)
        logger.info(f"Fetched {len(languages)} languages from project")
        return languages

    def export_project(
        self, format: str = "JSON", destination: str = "backup.zip"
    ) -> str:
        """
        Export project data from Tolgee and save it to a file.

        Args:
            format: Export format (e.g., JSON, XLIFF). Default: JSON.
            destination: File path to save the export (usually a .zip file).

        Returns:
            Absolute path to the saved backup file.
        """
        import os

        endpoint = f"/v2/projects/{self.project_id}/export"
        params = {
            "format": format,
            "zip": True,  # Always request a ZIP for full backup
        }

        logger.info(f"Exporting project data (Format: {format})...")

        # We use stream=True for potentially large file downloads
        response = self._make_request("GET", endpoint, params=params, stream=True)

        # Create directory if it doesn't exist
        os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)

        with open(destination, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)

        logger.info(f"Project backup saved to: {destination}")
        return os.path.abspath(destination)

    def test_connection(self) -> bool:
        """
        Simple connection test to verify API key and Project ID validity.
        """
        try:
            endpoint = f"/v2/projects/{self.project_id}"
            response = self._make_request("GET", endpoint)
            project_data = response.json()
            logger.info(f"Connected to Tolgee project: {project_data.get('name')}")
            return True
        except Exception as e:
            logger.error(f"Connection test failed: {e}")
            return False
