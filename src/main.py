"""
Main CLI application for Tolgee Translation Automation.

This module provides a command-line interface for:
- Testing API connections
- Checking translation statistics
- Running automated translations

It serves as the entry point for users to interact with the translation automation tools.
"""

import logging
import os
import sys
from typing import Optional

import click
from colorama import Fore, Style, init

from config import get_settings
from translator_service import TranslationService

# Initialize colorama for cross-platform colored output
init(autoreset=True)


# Configure logging
def setup_logging(level: str = "INFO"):
    """
    Setup logging configuration (Console + File).

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR)
    """
    # Create logs directory
    os.makedirs("logs", exist_ok=True)
    log_file = os.path.join("logs", "translation.log")

    # Formatters
    console_format = f"{Fore.CYAN}%(asctime)s{Style.RESET_ALL} - %(name)s - %(levelname)s - %(message)s"
    file_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

    # Handlers
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(
        logging.Formatter(console_format, datefmt="%Y-%m-%d %H:%M:%S")
    )

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter(file_format, datefmt="%Y-%m-%d %H:%M:%S")
    )

    # Root Logger Config
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        handlers=[console_handler, file_handler],
        force=True,  # Override any existing config
    )

    # Silence noisy third-party libraries
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("chardet").setLevel(logging.WARNING)
    logging.getLogger("charset_normalizer").setLevel(logging.WARNING)


@click.group()
@click.option(
    "--log-level",
    default=None,
    type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR"], case_sensitive=False),
    help="Set logging level (defaults to configuration)",
)
def cli(log_level: Optional[str]):
    """Tolgee Translation Automation - AI-powered translation workflow."""
    if not log_level:
        log_level = get_settings().log_level

    setup_logging(log_level)


@cli.command()
def test_connection():
    """Test connections to Tolgee and Groq APIs."""
    try:
        print(f"\n{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}Testing API Connections{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}\n")

        service = TranslationService()
        success = service.test_connections()

        if success:
            print(f"\n{Fore.GREEN}✅ All systems ready!{Style.RESET_ALL}\n")
            sys.exit(0)
        else:
            print(
                f"\n{Fore.RED}❌ Connection tests failed. Check your configuration.{Style.RESET_ALL}\n"
            )
            sys.exit(1)

    except Exception as e:
        print(f"\n{Fore.RED}❌ Error: {e}{Style.RESET_ALL}\n")
        sys.exit(1)


@cli.command()
def check():
    """
    Check translation statistics to see what work needs to be done.

    Displays a breakdown of untranslated and outdated keys for each configured language.
    """
    try:
        print(f"\n{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}Translation Statistics{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}\n")

        service = TranslationService()
        stats = service.get_translation_stats()

        if not stats:
            print(f"{Fore.GREEN}No target languages configured.{Style.RESET_ALL}\n")
            return

        total_untranslated = 0
        total_outdated = 0

        for language, data in stats.items():
            untranslated_count = data["untranslated_count"]
            outdated_count = data["outdated_count"]
            total_untranslated += untranslated_count
            total_outdated += outdated_count

            print(f"{Fore.CYAN}Language: {language.upper()}{Style.RESET_ALL}")
            print(
                f"  Untranslated keys: {Fore.YELLOW}{untranslated_count}{Style.RESET_ALL}"
            )
            print(
                f"  Outdated keys:     {Fore.YELLOW}{outdated_count}{Style.RESET_ALL}"
            )

            if untranslated_count > 0 and data["sample_keys"]:
                print(f"  Sample untranslated keys:")
                for key in data["sample_keys"][:3]:
                    print(f"    • {key}")

            if outdated_count > 0 and data["sample_outdated"]:
                print(f"  Sample outdated keys:")
                for key in data["sample_outdated"][:3]:
                    print(f"    • {key}")

            print()

        print(f"{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}")
        print(
            f"Total untranslated: {Fore.YELLOW}{total_untranslated}{Style.RESET_ALL}  |  "
            f"Total outdated: {Fore.YELLOW}{total_outdated}{Style.RESET_ALL}"
        )
        print(f"{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}\n")

    except Exception as e:
        print(f"\n{Fore.RED}❌ Error: {e}{Style.RESET_ALL}\n")
        sys.exit(1)


@cli.command()
def backup():
    """
    Backup the current state of translations from Tolgee.

    Downloads a full export of the project as a ZIP file containing JSONs.
    """
    try:
        import datetime

        from tolgee_client import TolgeeClient

        print(f"\n{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}Creating Project Backup{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}\n")

        client = TolgeeClient()

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"backups/tolgee_backup_{timestamp}.zip"

        print(f"{Fore.CYAN}Downloading project export...{Style.RESET_ALL}")
        path = client.export_project(destination=filename)

        print(f"\n{Fore.GREEN}✅ Backup created successfully!{Style.RESET_ALL}")
        print(f"File saved to: {Fore.YELLOW}{path}{Style.RESET_ALL}\n")

    except Exception as e:
        print(f"\n{Fore.RED}❌ Error: {e}{Style.RESET_ALL}\n")
        sys.exit(1)


@cli.command()
@click.option(
    "--language",
    "-l",
    help="Translate specific language (e.g., 'es', 'fr'). If not specified, translates all configured languages.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would be translated without actually doing it",
)
@click.option(
    "--update-stale",
    is_flag=True,
    help="Only update outdated (stale) translations — keys where base text changed after translation",
)
@click.option(
    "--only-translate",
    is_flag=True,
    help="Only translate missing keys — skip outdated translations",
)
def translate(
    language: Optional[str], dry_run: bool, update_stale: bool, only_translate: bool
):
    """
    Run the automated translation workflow.

    By default, translates both missing (untranslated) and outdated (stale) keys.
    Use --update-stale or --only-translate to restrict to a single pass.

    1. Fetches untranslated and/or outdated keys
    2. Sends to Groq AI
    3. Uploads translations
    4. Generates reports
    """
    try:
        settings = get_settings()

        if update_stale and only_translate:
            print(
                f"\n{Fore.RED}Error: --update-stale and --only-translate are mutually exclusive.{Style.RESET_ALL}\n"
            )
            sys.exit(1)

        if update_stale:
            mode = "outdated"
        elif only_translate:
            mode = "missing"
        else:
            mode = "all"

        print(f"\n{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}Tolgee Translation Automation{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}\n")

        print(f"{Fore.CYAN}Configuration:{Style.RESET_ALL}")
        print(f"  Base language: {settings.base_language}")
        print(f"  Target languages: {settings.target_languages}")
        print(f"  Batch size: {settings.batch_size}")
        print(f"  Review label: {settings.review_label}")
        print(f"  Groq model: {settings.ai_model}")
        print(f"  Mode: {Fore.YELLOW}{mode}{Style.RESET_ALL}")

        if dry_run:
            print(
                f"\n{Fore.MAGENTA}🔍 DRY RUN MODE - No changes will be made{Style.RESET_ALL}\n"
            )

        print()

        service = TranslationService()

        if dry_run:
            stats = service.get_translation_stats()

            print(f"{Fore.CYAN}Keys that would be translated:{Style.RESET_ALL}\n")

            for lang, data in stats.items():
                if language and lang != language:
                    continue

                parts = []
                if mode in ("missing", "all") and data["untranslated_count"]:
                    parts.append(
                        f"Missing: {Fore.YELLOW}{data['untranslated_count']}{Style.RESET_ALL}"
                    )
                if mode in ("outdated", "all") and data["outdated_count"]:
                    parts.append(
                        f"Outdated: {Fore.YELLOW}{data['outdated_count']}{Style.RESET_ALL}"
                    )
                if parts:
                    print(f"  {lang.upper()}: {'  '.join(parts)}")

            print(
                f"\n{Fore.GREEN}Dry run complete. Use without --dry-run to translate.{Style.RESET_ALL}\n"
            )
            return

        if not click.confirm(
            f"\n{Fore.YELLOW}Start translation?{Style.RESET_ALL}", default=True
        ):
            print(f"\n{Fore.RED}Translation cancelled.{Style.RESET_ALL}\n")
            return

        print()

        if language:
            translated, total, _ = service.translate_language(language, mode)
            results = {language: (translated, total)}
        else:
            results = service.translate_all_languages(mode)

        print(f"\n{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}Translation Summary{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'=' * 60}{Style.RESET_ALL}\n")

        total_translated = 0
        total_keys = 0

        for lang, (translated, total) in results.items():
            status = (
                f"{Fore.GREEN}✅{Style.RESET_ALL}"
                if translated == total
                else f"{Fore.YELLOW}⚠️{Style.RESET_ALL}"
            )
            print(
                f"{status} {lang.upper()}: {Fore.GREEN}{translated}{Style.RESET_ALL}/{total} keys translated"
            )

            total_translated += translated
            total_keys += total

        print(
            f"\n{Fore.CYAN}Overall: {Fore.GREEN}{total_translated}{Style.RESET_ALL}/{total_keys} keys translated{Style.RESET_ALL}"
        )

        if total_translated > 0:
            print(
                f"\n{Fore.MAGENTA}📝 Translated keys have been labeled with '{settings.review_label}' for review{Style.RESET_ALL}"
            )
            print(
                f"{Fore.MAGENTA}📊 Reports (CSV/MD) generated in 'reports/' directory{Style.RESET_ALL}"
            )

        print(f"\n{Fore.GREEN}✨ Translation complete!{Style.RESET_ALL}\n")

    except KeyboardInterrupt:
        print(f"\n\n{Fore.RED}Translation interrupted by user.{Style.RESET_ALL}\n")
        sys.exit(1)
    except Exception as e:
        print(f"\n{Fore.RED}❌ Error: {e}{Style.RESET_ALL}\n")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    cli()
