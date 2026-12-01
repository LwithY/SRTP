"""Extract only reviewable source files from downloaded official code archives.

The archives are never imported or executed. Paths are validated before writing.
"""

from __future__ import annotations

import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent / "code"
ARCHIVES = {
    "sociodojo": (ROOT / "sociodojo.zip", "SocioDojo-main"),
    "anomamind": (ROOT / "anomamind.zip", "AnomaMind-main"),
    "repower": (ROOT / "repower" / "RePower.zip", "RePower"),
}
SUFFIXES = {".py", ".ipynb", ".md", ".txt", ".json", ".yaml", ".yml"}
NAMES = {"LICENSE", "README", "README.md", "README.txt"}


def main() -> None:
    for project, (archive_path, prefix) in ARCHIVES.items():
        destination = ROOT / project / "source"
        count = 0
        with zipfile.ZipFile(archive_path) as archive:
            for item in archive.infolist():
                path = Path(item.filename)
                if item.is_dir() or not path.parts or path.parts[0] != prefix:
                    continue
                relative = Path(*path.parts[1:])
                if (relative.is_absolute() or ".." in relative.parts
                        or ".ipynb_checkpoints" in relative.parts):
                    continue
                if relative.suffix.lower() not in SUFFIXES and relative.name not in NAMES:
                    continue
                if project == "anomamind" and relative.parts[0] not in {"src", "data"} and relative.name not in {"README.md", "LICENSE", "requirements.txt"}:
                    continue
                if item.file_size > 5 * 1024 * 1024:
                    continue
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, target.open("wb") as output:
                    output.write(source.read())
                count += 1
        print(f"{project}: extracted {count} source files to {destination}")


if __name__ == "__main__":
    main()
