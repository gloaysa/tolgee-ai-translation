"""
Groq AI translation service (Raw HTTP Version).

This module handles communication with Groq API (or any OpenAI-compatible API) 
using standard HTTP requests. This removes the dependency on the 'groq' SDK 
and makes it cleaner to switch to other providers like OpenAI or Mistral 
just by changing the Base URL and API Key.
"""

import logging
import json
import re
import requests  # standard Requests library instead of specific SDK
from typing import Dict, List, Any
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from config import get_settings

logger = logging.getLogger(__name__)


class GroqTranslationError(Exception):
    """Custom exception for AI translation errors."""
    pass


class GroqTranslator:
    """Client for translating text using LLMs (Groq, OpenAI, etc.)."""
    
    def __init__(self):
        """Initialize HTTP client with API key."""
        self.settings = get_settings()
        self.api_key = self.settings.groq_api_key
        self.model = self.settings.groq_model
        
        # LEARNING NOTE: Using a standard URL allows us to switch providers easily.
        # For OpenAI, this would be: https://api.openai.com/v1/chat/completions
        self.api_url = "https://api.groq.com/openai/v1/chat/completions"
        
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
    
    def _create_translation_prompt(
        self,
        texts: Dict[str, str],
        source_language: str,
        target_languages: List[str]
    ) -> str:
        """
        Create a structured prompt for multi-language translation.
        
        Args:
            texts: Dictionary mapping keys to source text
            source_language: Source language code
            target_languages: List of target language codes
            
        Returns:
            Formatted prompt string
        """
        # Create input payload visualization for the prompt
        input_data = {
            "source_texts": texts,
            "source_language": source_language,
            "target_languages": target_languages
        }
        
        prompt = f"""You are a professional translator. 

INPUT DATA:
{json.dumps(input_data, ensure_ascii=False, indent=2)}

INSTRUCTIONS:
1. Translate all "source_texts" into EVERY language listed in "target_languages".
2. OUTPUT FORMAT: Return a JSON object where keys are language codes and values are objects mapping input keys to translations.
   Example Structure:
   {{
     "es": {{
       "hello_key": "Hola",
       "welcome_key": "Bienvenido"
     }},
     "fr": {{
       "hello_key": "Bonjour",
       "welcome_key": "Bienvenue"
     }}
   }}
3. Preserve the exact meaning, tone, and formatting (HTML, macros like {{var}}).
4. Return ONLY the valid JSON object. Do not add markdown code blocks like ```json.
"""
        return prompt
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(Exception)
    )
    def translate_batch(
        self,
        texts: Dict[str, str],
        source_language: str,
        target_languages: List[str]
    ) -> Dict[str, Dict[str, str]]:
        """
        Translate a batch of texts to MULTIPLE languages using HTTP API.
        
        Args:
            texts: Dictionary mapping keys to source text
            source_language: Source language code (e.g., 'en')
            target_languages: List of target language codes (e.g., ['es', 'fr'])
            
        Returns:
            Dictionary mapping language codes to (key -> translated_text) maps
            Example: {'es': {'greeting': 'Hola'}, 'fr': {'greeting': 'Bonjour'}}
            
        Raises:
            GroqTranslationError: If translation fails
        """
        if not texts or not target_languages:
            return {}
        
        logger.info(f"Translating {len(texts)} texts from {source_language} to {target_languages}")
        
        try:
            # Create the prompt
            prompt = self._create_translation_prompt(texts, source_language, target_languages)
            
            # Prepare standard OpenAI-format payload
            payload = {
                "model": self.model,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a professional translator that returns only valid JSON responses."
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "temperature": 0.3,
                "max_tokens": 4096,
                "response_format": {"type": "json_object"}
            }
            
            logger.debug(f"Sending request to LLM: {self.api_url}")
            
            # Send raw HTTP POST request
            response = requests.post(
                self.api_url,
                headers=self.headers,
                json=payload,
                timeout=60 # Extended timeout for AI generation
            )
            
            # Check for HTTP errors (401, 429, 500 etc)
            response.raise_for_status()
            
            # Parse response
            response_json = response.json()
            response_text = response_json["choices"][0]["message"]["content"]
            
            logger.debug(f"Raw LLM response: {response_text}")
            
            # Parse JSON content from the LLM
            try:
                translations_by_lang = json.loads(response_text)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse JSON response: {response_text}")
                raise GroqTranslationError(f"Invalid JSON response from LLM: {e}")
            
            # Basic validation and Placeholder Check
            placeholder_pattern = re.compile(r'(\{[^}]+\}|%[()]?[a-z])')
            
            for lang in target_languages:
                if lang not in translations_by_lang:
                    logger.warning(f"LLM did not return translations for language: {lang}")
                    translations_by_lang[lang] = {}
                
                # Check for missing keys in each language
                missing_keys = set(texts.keys()) - set(translations_by_lang[lang].keys())
                if missing_keys:
                    logger.warning(f"Missing keys in {lang}: {missing_keys}")
                    # Fallback to source text
                    for key in missing_keys:
                        translations_by_lang[lang][key] = texts[key]
                
                # Placeholder Validation
                for key, translated_text in translations_by_lang[lang].items():
                    source_text = texts.get(key, "")
                    
                    # Find placeholders in source
                    source_placeholders = set(placeholder_pattern.findall(source_text))
                    # Find placeholders in translation
                    trans_placeholders = set(placeholder_pattern.findall(translated_text))
                    
                    # If source has placeholders that are missing in translation
                    missing_placeholders = source_placeholders - trans_placeholders
                    
                    if missing_placeholders:
                        logger.error(f"⚠️ Placeholder mismatch for key '{key}' in '{lang}'. Missing: {missing_placeholders}")
                        logger.warning(f"Fallback to source text for '{key}' due to safety check.")
                        translations_by_lang[lang][key] = source_text # Safety fallback
            
            return translations_by_lang
            
        except Exception as e:
            error_msg = f"Translation API failed: {e}"
            logger.error(error_msg)
            raise GroqTranslationError(error_msg) from e
    
    def translate_single(
        self,
        text: str,
        source_language: str,
        target_language: str
    ) -> str:
        """
        Translate a single text using LLM.
        
        Args:
            text: Source text to translate
            source_language: Source language code
            target_language: Target language code
            
        Returns:
            Translated text
        """
        # Wrap single target language in list for the batch method
        result_map = self.translate_batch(
            {"text": text},
            source_language,
            [target_language]
        )
        
        # Extract result: result_map['es']['text']
        lang_results = result_map.get(target_language, {})
        return lang_results.get("text", text)
    
    def test_connection(self) -> bool:
        """
        Test the connection to LLM API.
        
        Returns:
            True if connection successful, False otherwise
        """
        try:
            # Try a simple translation
            test_result = self.translate_single(
                "Hello",
                "en",
                "es"
            )
            logger.info(f"LLM connection test successful. Test translation: {test_result}")
            return True
        except Exception as e:
            logger.error(f"LLM connection test failed: {e}")
            return False
