"""Verify and inventory the locally saved paper and code artifacts."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCES = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))["projects"]


def details(path: Path) -> dict[str, object]:
    with path.open("rb") as handle:
        prefix = handle.read(5)
    if path.suffix == ".pdf" and prefix != b"%PDF-":
        raise ValueError(f"Invalid PDF: {path}")
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            broken = archive.testzip()
        if broken is not None:
            raise ValueError(f"Broken ZIP member: {path}!{broken}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "path": path.relative_to(ROOT).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": digest.hexdigest(),
    }


def main() -> None:
    result: dict[str, object] = {"projects": {}}
    status: dict[str, dict[str, object]] = {}
    for source in SOURCES:
        project = source["id"]
        entry: dict[str, object] = {
            "paper_url": source["paper_url"],
            "code_url": source.get("code_url"),
            "code_commit": source.get("code_commit"),
            "observed_main_commit": source.get("observed_main_commit"),
            "artifacts": [],
        }
        for path in [ROOT / "papers" / f"{project}.pdf"]:
            if path.is_file():
                entry["artifacts"].append(details(path))
        if project == "repower" and (ROOT / "papers" / "repower_fulltext.xml").is_file():
            entry["fulltext_url"] = source["fulltext_url"]
            entry["artifacts"].append(details(ROOT / "papers" / "repower_fulltext.xml"))
        if project == "repower" and (ROOT / "papers" / "repower_supplementary.zip").is_file():
            entry["artifacts"].append(details(ROOT / "papers" / "repower_supplementary.zip"))
        archive = ROOT / "code" / ("repower/RePower.zip" if project == "repower" else f"{project}.zip")
        if archive.is_file():
            entry["artifacts"].append(details(archive))
        code_dir = ROOT / "code" / project
        if code_dir.is_dir():
            entry["source_files"] = [details(path) for path in sorted(code_dir.rglob("*"))
                                     if path.is_file() and path.suffix != ".zip"]
        result["projects"][project] = entry
        paper_assets = [item for item in entry["artifacts"] if str(item["path"]).startswith("papers/")]
        code_assets = [item for item in entry["artifacts"] if str(item["path"]).startswith("code/")]
        status[project] = {
            "paper": {"status": "present_pdf" if any(str(item["path"]).endswith(".pdf") for item in paper_assets)
                      else "present_fulltext_xml" if paper_assets else "missing",
                      "artifacts": paper_assets},
            "code": {"status": "present" if code_assets or entry.get("source_files")
                     else "not_publicly_verified" if not source.get("code_url") else "missing",
                     "artifacts": code_assets,
                     "extracted_source_files": len(entry.get("source_files", []))},
        }
    output = ROOT / "library_manifest.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "download_status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for project, entry in result["projects"].items():
        print(f"{project}: {len(entry['artifacts'])} archive/fulltext files, {len(entry.get('source_files', []))} extracted sources")


if __name__ == "__main__":
    main()
