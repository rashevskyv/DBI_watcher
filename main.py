from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
import sys

import requests

# --- Uberhand templates (config.ini) ---
FILE_HEADER_TEMPLATE = (";LANGUAGES\n\n"
"[Update list of translations]\n"
"-- DBI {tag_name}\n"
"catch_errors\n"
"download https://github.com/rashevskyv/DBI_watcher/raw/main/output/config.ini '/config/uberhand/downloads/dbi.config.ini'\n"
"move '/config/uberhand/downloads/dbi.config.ini' '/switch/.packages/DBI/Fan Translations/config.ini'\n\n"
)

ENTRY_TEMPLATE = (
    "[{lang_long}]\n"
    "catch_errors\n"
    "download https://github.com/rashevskyv/DBIPatcher/releases/latest/download/{dbi_name} /switch/DBI/DBI_new.nro\n"
    "download https://github.com/rashevskyv/DBIPatcher/releases/latest/download/translation_{lang_short}.bin /switch/DBI/translation_new.bin\n"
    "mv /switch/DBI/DBI_new.nro /switch/DBI/DBI.nro\n"
    "mv /switch/DBI/translation_new.bin /switch/DBI/translation.bin\n"
)

# --- Ultrahand templates (package.ini) ---
ULTRA_FILE_HEADER_TEMPLATE = (
    ";title='DBI Fan Translations'\n"
    ";creator='Kefir Team'\n"
    ";version='{tag_name}'\n"
    ";color='green'\n\n"
    "[Update list of translations]\n"
    "try:\n"
    "notify-now 'Updating translation list...'\n"
    "download https://github.com/rashevskyv/DBI_watcher/raw/main/output/package.ini '/config/ultrahand/downloads/dbi.package.ini'\n"
    "move '/config/ultrahand/downloads/dbi.package.ini' '/switch/.packages/DBI/Fan Translations/package.ini'\n\n"
)

ULTRA_ENTRY_TEMPLATE = (
    "[{lang_long}]\n"
    "try:\n"
    "notify-now 'Installing {lang_long}...'\n"
    "download https://github.com/rashevskyv/DBIPatcher/releases/latest/download/{dbi_name} /switch/DBI/DBI_new.nro\n"
    "download https://github.com/rashevskyv/DBIPatcher/releases/latest/download/translation_{lang_short}.bin /switch/DBI/translation_new.bin\n"
    "move /switch/DBI/DBI_new.nro /switch/DBI/DBI.nro\n"
    "move /switch/DBI/translation_new.bin /switch/DBI/translation.bin\n"
)
CONFIG_FILENAME = "config.ini"
PACKAGE_FILENAME = "package.ini"
DEFAULT_STATE_FILE = Path("state.json")
DEFAULT_LANG_MAP_FILE = Path("languages.json")
DEFAULT_OUTPUT_DIR = Path("output")
GITHUB_RELEASES_API = "https://api.github.com/repos/rashevskyv/DBIPatcher/releases/latest"
# DBIPatcher keeps the full name of every language it ships; a code added there shows up here by name.
PATCHER_LANGUAGES_URL = "https://raw.githubusercontent.com/rashevskyv/DBIPatcher/master/data/languages.json"


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def fetch_patcher_languages() -> dict[str, str]:
    """Language names from DBIPatcher; empty if they cannot be fetched."""
    try:
        response = requests.get(PATCHER_LANGUAGES_URL, timeout=30)
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as err:
        print(f"Could not fetch language names from DBIPatcher: {err}", file=sys.stderr)
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str) and v}


def merge_language_names(remote: dict[str, str], local: dict[str, str]) -> dict[str, str]:
    """DBIPatcher names fill in new codes; the local file wins for codes it lists."""
    return {**remote, **local}


def save_json(path: Path, payload: dict) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def fetch_latest_release() -> dict:
    response = requests.get(GITHUB_RELEASES_API, timeout=30)
    response.raise_for_status()
    return response.json()


def parse_assets(release: dict) -> tuple[str, str, list[str]]:
    assets = release.get("assets", [])
    tag_name = release.get("tag_name", "unknown")
    version = None
    dbi_name = None
    languages: list[str] = []
    for asset in assets:
        name = asset.get("name", "")
        lower_name = name.lower()

        # Шукаємо основний NRO файл (за маскою DBI*.nro)
        if lower_name.startswith("dbi") and lower_name.endswith(".nro"):
            dbi_name = name
            # Спробуємо витягти версію з імені файлу або тегу
            if lower_name.endswith(".ru_patched.nro"):
                parts = name.split(".")
                if len(parts) == 4:  # DBI.{version}.ru_patched.nro
                    version = parts[1]
            
            if version is None:
                # Спробуємо витягти версію з тегу (наприклад "dbi-658" -> "658")
                if "-" in tag_name:
                    version = tag_name.split("-")[-1]
                else:
                    version = tag_name

        # Шукаємо файли перекладів
        if lower_name.startswith("translation_") and lower_name.endswith(".bin"):
            # translation_{lang_code}.bin
            lang_code = name[12:-4]  # Видаляємо "translation_" та ".bin"
            languages.append(lang_code)

    if version is None or dbi_name is None or not languages:
        raise ValueError("No DBI assets found in the latest release")
    languages.sort()
    return version, dbi_name, languages


def _render_ini(
    header_template: str,
    entry_template: str,
    tag_name: str,
    version: str,
    dbi_name: str,
    languages: list[str],
    lang_map: dict[str, str],
) -> tuple[str, list[str]]:
    rendered: list[tuple[str, str, str]] = []
    for lang_code in languages:
        long_name = lang_map.get(lang_code, lang_code)
        block = entry_template.format(
            lang_long=long_name,
            version=version,
            dbi_name=dbi_name,
            lang_short=lang_code,
        ).rstrip()
        rendered.append((long_name.casefold(), lang_code, block))
    rendered.sort(key=lambda item: (item[0], item[1]))

    header = header_template.format(tag_name=tag_name).rstrip()

    blocks: list[str] = [header]
    ordered_codes: list[str] = []
    for _, lang_code, block in rendered:
        blocks.append(block)
        ordered_codes.append(lang_code)

    content = "\n\n".join(blocks)
    if not content.endswith("\n"):
        content += "\n"
    return content, ordered_codes


def render_config_ini(
    tag_name: str, version: str, dbi_name: str, languages: list[str], lang_map: dict[str, str]
) -> tuple[str, list[str]]:
    return _render_ini(FILE_HEADER_TEMPLATE, ENTRY_TEMPLATE, tag_name, version, dbi_name, languages, lang_map)


def render_package_ini(
    tag_name: str, version: str, dbi_name: str, languages: list[str], lang_map: dict[str, str]
) -> tuple[str, list[str]]:
    return _render_ini(ULTRA_FILE_HEADER_TEMPLATE, ULTRA_ENTRY_TEMPLATE, tag_name, version, dbi_name, languages, lang_map)


def clear_output_dir(output_dir: Path) -> None:
    for entry in output_dir.iterdir():
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()


def update_state(
    state_path: Path,
    release_id: int,
    tag_name: str,
    version: str,
    languages: list[str],
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    state_payload = {
        "last_release_id": release_id,
        "last_tag": tag_name,
        "last_version": version,
        "languages": languages,
        "updated_at": now_iso,
    }
    save_json(state_path, state_payload)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Watch DBIPatcher releases and build Ultrahand config.ini archive"
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory to store generated artifacts",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        default=DEFAULT_STATE_FILE,
        help="Path to store release tracking state",
    )
    parser.add_argument(
        "--languages",
        type=Path,
        default=DEFAULT_LANG_MAP_FILE,
        help="JSON file with language mapping",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force regeneration even if release was already processed",
    )
    args = parser.parse_args()

    lang_map = merge_language_names(fetch_patcher_languages(), load_json(args.languages))
    if not lang_map:
        print(f"Language mapping file is empty or missing: {args.languages}", file=sys.stderr)
        return 1

    state = load_json(args.state_file)
    try:
        release = fetch_latest_release()
    except requests.HTTPError as err:
        print(f"Failed to query GitHub releases: {err}", file=sys.stderr)
        return 1

    release_id = release.get("id")
    if release_id is None:
        print("Latest release payload does not contain an id", file=sys.stderr)
        return 1

    if state.get("last_release_id") == release_id and not args.force:
        print("Latest release was already processed. Use --force to rebuild.")
        return 0

    try:
        version, dbi_name, languages = parse_assets(release)
    except ValueError as err:
        print(str(err), file=sys.stderr)
        return 1

    # Отримуємо тег релізу (наприклад, "dbi-658" або просто "658")
    release_tag = release.get("tag_name", f"dbi-{version}")

    # Передаємо release_tag у функцію рендерингу
    config_content, ordered_codes = render_config_ini(release_tag, version, dbi_name, languages, lang_map)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    clear_output_dir(args.output_dir)

    config_path = args.output_dir / CONFIG_FILENAME
    config_path.write_text(config_content, encoding="utf-8")

    package_content, _ = render_package_ini(release_tag, version, dbi_name, languages, lang_map)
    package_path = args.output_dir / PACKAGE_FILENAME
    package_path.write_text(package_content, encoding="utf-8")

    update_state(args.state_file, release_id, release_tag, version, ordered_codes)

    print(f"Prepared package for release {release_tag} with version {version}.")
    print(f"Languages: {', '.join(ordered_codes)}")
    print(f"config.ini:  {config_path}")
    print(f"package.ini: {package_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())