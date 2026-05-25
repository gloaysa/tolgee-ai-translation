# Tolgee Translation AI

A powerful, AI-driven automation tool for [Tolgee](https://tolgee.io) projects. This tool automatically identifies untranslated keys, uses Groq's Large Language Models (LLMs) to translate them professionally, and commits the changes back to Tolgee with review labels.

## Features

- **Automated Discovery**: Fetches all supported languages and untranslated keys from your Tolgee project.
- **AI-Powered**: Uses Groq (Llama 3) for high-quality, context-aware translations.
- **Optimized Workflow**: Supports streaming chunk-based processing (Fetch 5 → Translate 5 → Upload) for maximum efficiency.
- **Safety First**:
  - **Project Backup**: Dedicated `backup` command to export your project state before any automation runs.
  - **Placeholder Validation**: Ensures variables like `{name}` or `{count, plural, ...}` are preserved.
  - **Review Workflows**: Automatically tags translations with `ai-review` for human oversight.
  - **Non-Destructive**: Only translates keys that are truly missing values in the target language.
- **Reporting**: Generates detailed CSV and Markdown reports for every run.
- **Logging**: Comprehensive logs (including API headers/bodies) saved to `logs/translation.log`.

## Quick Start
1.  **Clone and Prep**:
    ```bash
    git clone <repository-url>
    cd tolgee-tranalion
    ```

2.  **Install dependencies**:
    ```bash
    # Create virtual environment
    python3 -m venv venv
    source venv/bin/activate
    
    # Install packages
    pip install -r requirements.txt
    ```

3.  **Configure Environment**:
    Create a `.env` file in the project root:
    ```ini
    TOLGEE_API_URL=http://localhost:8181  # or https://app.tolgee.io
    TOLGEE_API_KEY=tgpk_...                # Your Project API Key
    TOLGEE_PROJECT_ID=1                    # Your Project ID

    AI_PROVIDER_API_URL=https://api.groq.com/openai/v1/chat/completions
    AI_API_KEY=gsk_...
    AI_MODEL=llama-3.3-70b-versatile

    # Settings
    BASE_LANGUAGE=en
    BATCH_SIZE=20
    REVIEW_LABEL=ai-review
    LOG_LEVEL=DEBUG
    ```

4.  **Run the Tool**:
    ```bash
    # 1. First, take a backup!
    python src/main.py backup

    # 2. Check untranslated keys
    python src/main.py check

    # 3. Start automated translation
    python src/main.py translate
    ```

5.  **View Reports**:
    Check the `reports/` directory for run summaries.

## Development

- **Architecture**:
  - `src/main.py`: CLI entry point.
  - `src/translator_service.py`: Orchestrates the Fetch → Translate → Upload workflow.
  - `src/tolgee_client.py`: Robust API wrapper with pagination and export capabilities.
  - `src/groq_translator.py`: AI logic with safety and placeholder validation.
  - `backups/`: Local storage for project exports (.zip).
  - `logs/`: Application operation logs.

See [DESIGN.md](DESIGN.md) for deeper architectural insights.
