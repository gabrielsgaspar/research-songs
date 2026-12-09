"""Stage a validated Navahang archive and its derived tables without requests."""

import argparse
import gzip
import hashlib
import json
import shutil
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from songs.common import manifests, paths, tar_parts
from songs.stage_00_ingest.dumps import build_dump

SOURCE = "navahang"
ORIGIN = {"url": "https://www.navahang.com", "retrieved_utc": None, "license": None}


def _verified(path: Path, entry: dict) -> None:
    with path.open(mode="rb") as stream:
        sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    if (path.stat().st_size, sha256) != (entry["bytes"], entry["sha256"]):
        raise ValueError(f"{path.name} differs from its manifest")


def _read_outputs(source: Path, day: str) -> tuple[dict, list[Path]]:
    interim = source / "interim" / day
    report = json.loads((interim / "integration_manifest.json").read_text(encoding="utf-8"))
    if (report["source"], report["snapshot"]) != (SOURCE, day):
        raise ValueError("The integration manifest names a different source or snapshot")
    files = []
    for entry in report["outputs"]:
        path = source / entry["path"]
        if not path.resolve().is_relative_to(source):
            raise ValueError("An output path leads outside the source folder")
        _verified(path, entry)
        files.append(path)
    db_entry = next(entry for entry in report["inputs"] if entry["path"] == "queue.sqlite")
    _verified(source / "queue.sqlite", db_entry)
    return report, files


def _stage_pages(source: Path, day: str, staging: Path) -> int:
    manifest = source / "interim" / day / "archive_inventory.parquet"
    queue = source / "queue.sqlite"
    pages = staging / "pages"
    pages.mkdir(parents=True)
    with (
        closing(sqlite3.connect(queue.as_uri() + "?mode=ro", uri=True)) as db,
        duckdb.connect() as table,
    ):
        db.execute("BEGIN")
        extra = dict(db.execute("SELECT url,html_gzip FROM discovered WHERE state='complete'"))
        rows = (
            table.read_parquet(str(manifest))
            .filter("fetch_state='complete'")
            .project("requested_url, archive_ref, html_bytes, html_sha256")
        )
        count = 0
        for url, ref, size, sha256 in rows.fetchall():
            name = hashlib.sha256(url.encode("utf-8")).hexdigest() + ".html.gz"
            if ref == "queue.sqlite":
                compressed = extra.pop(url)
            else:
                if ref != f"pages/{name}":
                    raise ValueError(f"Unexpected archive reference for {url}")
                compressed = (source / ref).read_bytes()
            body = gzip.decompress(compressed)
            if (len(body), hashlib.sha256(body).hexdigest()) != (size, sha256):
                raise ValueError(f"Archived HTML differs from the audit for {url}")
            with (pages / name).open(mode="xb") as output:
                output.write(compressed)
            count += 1
        if extra:
            raise ValueError("The discovery queue contains HTML missing from the audit")
    return count


def _pack_pages(staging: Path, work: Path, destination: Path, count: int) -> dict[str, int]:
    parts = list(tar_parts.pack(staging, work, folders=("pages",)))
    tar_parts.write_members(work, destination)
    groups = defaultdict(list)
    for row in tar_parts.read_members(destination):
        groups[row.part].append(row)
    if sum(map(len, groups.values())) != count or any(part.skipped for part in parts):
        raise ValueError("The packed archive is missing HTML")
    for part in parts:
        errors = tar_parts.verify_part(part.path, groups[part.name])
        if errors:
            raise ValueError(f"{part.name}: {errors[0]}")
        part.path.replace(destination / part.name)
    return {"parts": len(parts), "members": count, "skipped": 0}


def _copy_evidence(source: Path, destination: Path, archive_day: str) -> None:
    (destination / "evidence").mkdir()
    shutil.copyfile(source / "queue.sqlite", destination / "evidence" / "queue.sqlite")
    shutil.copyfile(source / "robots.txt", destination / "evidence" / "robots.txt")
    first = [item for item in (source / "raw").glob(f"{archive_day}T*/sitemaps") if item.is_dir()]
    if len(first) != 1:
        raise ValueError("Expected one archived sitemap directory for the crawl start")
    shutil.copytree(first[0], destination / "sitemaps")
    for file in sorted((source / "raw").glob("*/robots.txt")):
        shutil.copyfile(file, destination / "evidence" / f"robots-{file.parent.name}.txt")


def stage(source: Path, data: Path, archive_day: str, day: str) -> dict:
    """Package the raw HTML, keep the audited Parquet, and rebuild the standard dump."""
    source = source.resolve()
    if paths.check_day(archive_day) >= paths.check_day(day):
        raise ValueError("The archived crawl must begin before the parsed snapshot date")
    original = paths.raw_dir(data, SOURCE, archive_day)
    parsed = paths.raw_dir(data, SOURCE, day)
    clean = paths.clean_dump_dir(data, SOURCE, day)
    if any(folder.exists() for folder in (original, parsed, clean)):
        raise FileExistsError("A Navahang version folder already exists")
    report, files = _read_outputs(source, day)
    staging = data / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="navahang-", dir=staging) as temporary:
        work = Path(temporary)
        tree = work / "tree"
        archive = paths.raw_dir(tree, SOURCE, archive_day)
        derived = paths.raw_dir(tree, SOURCE, day)
        archive.mkdir(parents=True)
        (derived / "qc").mkdir(parents=True)
        (derived / "verified").mkdir()
        count = _stage_pages(source, day, work / "input")
        if count != report["counts"]["html_hashed"]:
            raise ValueError("The number of archived HTML pages differs from the audit")
        print(f"Verified {count:,} archived HTML pages", flush=True)
        counts = _pack_pages(work / "input", work / "pack", archive, count)
        print(f"Verified {counts['parts']} packed archive parts", flush=True)
        _copy_evidence(source, archive, archive_day)
        for file in files:
            sub = "qc" if file.parent.name == "qc" else "verified"
            shutil.copyfile(file, derived / sub / file.name)
        parsed_input = source / "bilingual" / "raw" / SOURCE / day
        for name in (
            "navahang_lyrics.parquet",
            "navahang_artist_songs.parquet",
            "navahang_artist_names.parquet",
        ):
            file = parsed_input / name
            entry = next(e for e in report["inputs"] if source / e["path"] == file)
            _verified(file, entry)
            shutil.copyfile(file, derived / name)
        shutil.copyfile(
            source / "interim" / day / "integration_manifest.json",
            derived / "integration_manifest.json",
        )
        manifests.write_manifest(
            tree,
            archive,
            "raw",
            source=SOURCE,
            origin=ORIGIN,
            counts=counts,
            notes=(
                "The date is the start of the sitemap crawl. The archive includes all saved "
                "sitemap and discovery responses. The input queue lacked original request "
                "receipts and the initial sitemap page fetch times."
            ),
        )
        raw_input = paths.data_relative(tree, derived)
        manifests.write_manifest(
            tree,
            derived,
            "raw",
            source=SOURCE,
            origin=ORIGIN,
            inputs=[paths.data_relative(tree, archive)],
            counts=report["counts"],
            notes="The tables retain the original Persian and Latin metadata and the audit files.",
        )
        result = build_dump(SOURCE, derived, raw_input, tree, family="site_snapshot", day=day)
        if result.get("songs_out") != report["counts"]["songs_with_lyrics"]:
            raise ValueError("The standard dump no longer matches the audited lyric song count")
        for verified, destination in (
            (archive, original),
            (derived, parsed),
            (paths.clean_dump_dir(tree, SOURCE, day), clean),
        ):
            destination.parent.mkdir(parents=True, exist_ok=True)
            verified.rename(destination)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Folder of the validated local crawl")
    parser.add_argument("--archive-day", required=True, help="UTC start date of the sitemap crawl")
    parser.add_argument("--day", default=datetime.now(UTC).strftime("%Y%m%d"))
    args = parser.parse_args()
    result = stage(args.source, paths.data_root(), args.archive_day, args.day)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
