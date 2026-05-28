# Design Document: Tolgee Translation AI Automation

## 1. Overview
This tool automates the translation workflow for projects using [Tolgee](https://tolgee.io). It identifies untranslated and outdated (stale) keys across all project languages, uses Groq's Llama-3 models for professional AI translation, and uploads the results back to Tolgee with review labels.

## 2. Architecture
The application follows a modular service-oriented architecture:

- **CLI (`main.py`)**: Entry point using `click`. Handles user commands, logging setup, and terminal output styling.
- **Service Layer (`translator_service.py`)**: Orchestrates the business logic. It coordinates between the Tolgee API and the Groq AI client.
- **Tolgee Client (`tolgee_client.py`)**: Wrapper for Tolgee REST API. Handles authentication, pagination, fetching keys, detecting outdated translations, and uploading translations.
- **Groq Client (`groq_translator.py`)**: Manages communication with Groq AI. Handles prompt engineering, JSON response formatting, and multi-language support.
- **Config (`config.py`)**: Pydantic-based settings management with `.env` support and validation.

## 3. Key Workflows

### 3.1 Translation Flow
1. **Discovery**: Fetches all supported languages from the project (excluding the base language).
2. **Analysis (Two Passes)**:
   - **Pass 1 - Missing Keys**: Fetches keys where the target language has `state=UNTRANSLATED` using `filterUntranslatedAny=true`.
   - **Pass 2 - Outdated Keys**: Fetches keys where the target language has `outdated=true` using `filterOutdatedLanguage=<lang>`. Tolgee automatically sets this flag when the base language text is modified after translation.
3. **Batching**: Splits keys into configurable batches (default: 20) to stay within AI context windows and rate limits.
4. **AI Processing**: 
   - Sends batch JSON to Groq. 
   - Uses a "System Prompt" that enforces professional tone and JSON output format.
5. **Ingestion**:
   - Uploads translated text back to Tolgee project-wide.
   - Adds an `ai-review` label to every updated key for manual QA.
6. **Reporting**: Generates a CSV and Markdown report in `reports/` for audit logs.

### 3.2 Stale Translation Detection
Tolgee's API provides built-in support for detecting stale translations:
- **`filterOutdatedLanguage=<lang>`**: API parameter that returns keys where the specified language has an outdated translation flag.
- **`outdated` field**: Each translation object includes a boolean `outdated` field, set to `true` when the base language text was modified after the last translation.
- **`set-outdated-flag` endpoint**: Tolgee's `PUT /v2/projects/{id}/translations/{translationId}/set-outdated-flag/{state}` endpoint manages this flag.

The tool leverages Tolgee's built-in tracking rather than implementing its own diffing mechanism. When a translation is updated via the API, Tolgee automatically clears the outdated flag.

## 4. Design Decisions

### Pagination Logic
The Tolgee API defaults to returning only a subset of keys. We implemented a `while True` loop in `TolgeeClient.get_keys` that follows the `totalPages` meta-data to ensure 100% project coverage.

### Rate Limit Handling & Resilience
We use the `tenacity` library to implement exponential backoff on all API calls. This handles temporary network issues or Groq/Tolgee rate limits gracefully.

### Data Integrity
The `GroqTranslator` uses `response_format={"type": "json_object"}`. This forces the model to return valid JSON, which we then parse and validate against our original key list. If keys are missing in the AI response, the tool falls back to the original text to prevent data loss.

### Translation State Tracking
Instead of client-side text comparison (`if base_value and not target_value`), we use Tolgee's native `state` field (`UNTRANSLATED`, `TRANSLATED`, `REVIEWED`, `DISABLED`) and the `outdated` boolean flag. This is more reliable and avoids edge cases where text is empty string vs null.

### Streaming Consume Mode
Both passes (missing and outdated) use a "consume" mode where we stay on page 0 after successful translations. Since translated keys disappear from filtered API results, this naturally shifts remaining keys up, avoiding the need to advance pages for completed work.

## 5. Security
- **API Keys**: Managed via `.env` file (never hardcoded).
- **Validation**: Pydantic ensures that misconfigured variables (like a malformed Project ID) stop the execution before making requests.

## 6. CLI Modes
```
$ python src/main.py translate                    # both missing + outdated (default)
$ python src/main.py translate --only-translate   # missing keys only
$ python src/main.py translate --update-stale     # outdated keys only
$ python src/main.py translate --dry-run          # preview what would be translated
$ python src/main.py check                        # show missing and outdated counts
```

## 7. Future Roadmap
- **Parallel Processing**: Use Python's `asyncio` or `threading` to translate multiple languages simultaneously.
- **Placeholder Validation**: Add regex checks to ensure macros like `{username}` or `%s` are preserved across translations.
- **Smart Context**: Feed key namespace and descriptions to the AI for better contextual accuracy.
