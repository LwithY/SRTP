"""Download verified paper PDFs and official code archives into this directory.

Run from a normal networked environment:
    python GPT_lib/fetch_sources.py --all

Archives are stored without executing or extracting third-party code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
SOURCES = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))["projects"]
USER_AGENT = "SRTP-research-library/1.0 (+academic use)"


def download(url: str, destination: Path, max_bytes: int) -> dict[str, object]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = Request(url, headers={"User-Agent": USER_AGENT})
    temporary = destination.with_suffix(destination.suffix + ".part")
    digest = hashlib.sha256()
    size = 0
    try:
        with urlopen(request, timeout=20) as response, temporary.open("wb") as output:
            declared = response.headers.get("Content-Length")
            if declared and int(declared) > max_bytes:
                raise ValueError(f"文件超过大小限制：{declared} bytes")
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError(f"文件超过大小限制：{size} bytes")
                digest.update(chunk)
                output.write(chunk)
        with temporary.open("rb") as saved:
            signature = saved.read(5)
        if destination.suffix.lower() == ".pdf" and signature != b"%PDF-":
            raise ValueError("响应不是 PDF；可能是网站访问验证页")
        if destination.suffix.lower() == ".zip" and not signature.startswith(b"PK"):
            raise ValueError("响应不是 ZIP 归档")
        temporary.replace(destination)
        return {"status": "downloaded", "path": str(destination.relative_to(ROOT)),
                "bytes": size, "sha256": digest.hexdigest(), "url": url}
    except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
        temporary.unlink(missing_ok=True)
        return {"status": "failed", "url": url, "error": f"{type(exc).__name__}: {exc}"}


def zenodo_files(max_bytes: int) -> list[tuple[str, str]]:
    request = Request("https://zenodo.org/api/records/14216501", headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=20) as response:
        data = response.read(min(max_bytes, 5 * 1024 * 1024) + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ValueError("Zenodo 元数据过大")
    record = json.loads(data)
    files = record.get("files", [])
    return [(file["key"], file["links"]["self"]) for file in files]


def github_json(url: str) -> dict[str, object]:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=20) as response:
        payload = response.read(5 * 1024 * 1024 + 1)
    if len(payload) > 5 * 1024 * 1024:
        raise ValueError("GitHub 元数据过大")
    return json.loads(payload)


def download_repower_paper(url: str, max_bytes: int) -> dict[str, object]:
    package = ROOT / "papers" / "repower_supplementary.zip"
    fetched = download(url, package, max_bytes)
    if fetched["status"] != "downloaded":
        return fetched
    try:
        with zipfile.ZipFile(package) as archive:
            member = next((item for item in archive.infolist()
                           if Path(item.filename).name == "mmc2.pdf"), None)
            if member is None or member.file_size > max_bytes:
                raise ValueError("补充资料中未找到篇章和附录合并的 mmc2.pdf")
            payload = archive.read(member)
        if not payload.startswith(b"%PDF-"):
            raise ValueError("mmc2.pdf 内容不是 PDF")
        paper = ROOT / "papers" / "repower.pdf"
        paper.write_bytes(payload)
        return {"status": "downloaded", "path": str(paper.relative_to(ROOT)),
                "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
                "url": url, "package": str(package.relative_to(ROOT))}
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        return {"status": "failed", "url": url, "error": f"{type(exc).__name__}: {exc}"}


def download_news_code(max_bytes: int) -> dict[str, object]:
    """The full repository ZIP contains large datasets; acquire the actual source tree only."""
    owner_repo = "daydreamer-amelia/From_News_to_Forecast"
    try:
        commit = github_json(f"https://api.github.com/repos/{owner_repo}/commits/main")["sha"]
        tree = github_json(f"https://api.github.com/repos/{owner_repo}/git/trees/{commit}?recursive=1")
        if tree.get("truncated"):
            raise ValueError("GitHub 文件树被截断，拒绝保存不完整清单")
        files = [row["path"] for row in tree.get("tree", []) if row.get("type") == "blob"]
        suffixes = {".py", ".sh", ".ipynb", ".md", ".txt", ".json", ".yaml", ".yml"}
        selected = [
            path for path in files
            if (
                path in {"LICENSE", "README.md", "requirements.txt"}
                or path.startswith(("Agent/code/", "templates/", "utils/"))
                or ("/" not in path and Path(path).suffix in suffixes)
            ) and Path(path).suffix in suffixes | {""}
        ]
        downloaded = 0
        failures: dict[str, object] = {}
        for path in selected:
            if Path(path).is_absolute() or ".." in Path(path).parts:
                failures[path] = {"status": "failed", "error": "unsafe path"}
                continue
            url = f"https://raw.githubusercontent.com/{owner_repo}/{commit}/{path}"
            result = download(url, ROOT / "code" / "from_news_to_forecast" / path, min(max_bytes, 50 * 1024 * 1024))
            if result["status"] == "downloaded":
                downloaded += 1
            else:
                failures[path] = result
        return {
            "status": "downloaded" if not failures else "partial",
            "repository": f"https://github.com/{owner_repo}",
            "commit": commit, "selected_files": len(selected), "downloaded_files": downloaded,
            "excluded": "data/, Agent/Data_all/, img/ and non-source files",
            "failures": failures,
        }
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description="获取 GPT_lib 清单中的官方论文和代码归档")
    parser.add_argument("--all", action="store_true", help="下载论文、GitHub 归档与 RePower Zenodo 归档")
    parser.add_argument("--papers", action="store_true", help="下载论文 PDF")
    parser.add_argument("--code", action="store_true", help="下载三个公开 GitHub 仓库的 ZIP 快照")
    parser.add_argument("--repower", action="store_true", help="下载 Zenodo 公布的 RePower 原始档案")
    parser.add_argument("--only", choices=[item["id"] for item in SOURCES], help="只处理指定项目")
    parser.add_argument("--max-mb", type=int, default=256, help="单文件大小上限，默认 256 MB")
    args = parser.parse_args()
    if not (args.all or args.papers or args.code or args.repower):
        parser.error("请指定 --all、--papers、--code 或 --repower")
    max_bytes = args.max_mb * 1024 * 1024
    results: dict[str, dict[str, object]] = {}
    for item in SOURCES:
        project_id = item["id"]
        if args.only and project_id != args.only:
            continue
        results[project_id] = {}
        if args.all or args.papers:
            results[project_id]["paper"] = (
                download_repower_paper(item["pdf_package_url"], max_bytes)
                if project_id == "repower" else
                download(item["pdf_url"], ROOT / "papers" / f"{project_id}.pdf", max_bytes)
            )
        if (args.all or args.code) and project_id == "from_news_to_forecast":
            results[project_id]["code"] = download_news_code(max_bytes)
        elif (args.all or args.code) and item.get("code_archive_url"):
            results[project_id]["code"] = download(
                item["code_archive_url"], ROOT / "code" / f"{project_id}.zip", max_bytes,
            )
        elif (args.all or args.code) and not item.get("code_url"):
            results[project_id]["code"] = {"status": "not_publicly_verified"}

    if (args.all or args.repower) and (not args.only or args.only == "repower"):
        results.setdefault("repower", {})
        try:
            files = zenodo_files(max_bytes)
            if not files:
                raise ValueError("Zenodo 记录没有可下载文件")
            results["repower"]["zenodo"] = {
                name: download(url, ROOT / "code" / "repower" / Path(name).name, max_bytes)
                for name, url in files
            }
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            results["repower"]["zenodo"] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}

    status_file = ROOT / "download_status.json"
    previous = json.loads(status_file.read_text(encoding="utf-8")) if status_file.exists() else {}
    for project_id, result in results.items():
        previous.setdefault(project_id, {}).update(result)
    status_file.write_text(json.dumps(previous, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for project_id, result in results.items():
        print(f"{project_id}: {json.dumps(result, ensure_ascii=False)}")
    print(f"下载状态已写入 {status_file}")
    def failed(value: object) -> bool:
        if isinstance(value, dict):
            return value.get("status") == "failed" or any(failed(child) for child in value.values())
        return False

    return 1 if failed(results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
