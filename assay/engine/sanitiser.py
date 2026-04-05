"""Strip comments from artefact files to prevent group identity leakage.

HTML comments (<!-- ... -->), CSS comments (/* ... */), and JS single-line
comments (// ...) are removed. Original files are overwritten in place.
"""

from __future__ import annotations

import re
from pathlib import Path


def strip_comments(content: str) -> str:
    """Remove HTML, CSS, and JS comments from content."""
    # HTML comments
    content = re.sub(r"<!--[\s\S]*?-->", "", content)
    # CSS/JS block comments
    content = re.sub(r"/\*[\s\S]*?\*/", "", content)
    # JS single-line comments (only on their own line to avoid breaking URLs)
    content = re.sub(r"^\s*//.*$", "", content, flags=re.MULTILINE)
    return content


def sanitise_artefacts(artefacts_dir: Path, extension: str = ".html") -> list[str]:
    """Strip comments from all artefact files with the given extension.

    Returns list of artefact IDs that were modified (had comments removed).
    """
    modified: list[str] = []
    for path in sorted(artefacts_dir.glob(f"*{extension}")):
        original = path.read_text(encoding="utf-8")
        stripped = strip_comments(original)
        if stripped != original:
            path.write_text(stripped, encoding="utf-8")
            modified.append(path.stem)
    return modified
