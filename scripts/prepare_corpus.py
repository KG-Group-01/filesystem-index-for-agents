"""Import the two group releases without running any code contained in them."""

import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import ZipFile


def zip_name(info):
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("utf-8")
    except UnicodeError:
        return info.filename


def relative_parts(value):
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise ValueError("invalid manifest path")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError("manifest path must stay below the corpus root")
    return parts


def portable_path(value):
    parts = relative_parts(value)
    # One supplied Notebook has a literal '>'. Keep a visible, reversible mapping.
    parts = [part.replace(">", "＞") for part in parts]
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
        p + n for p in ("COM", "LPT") for n in "123456789¹²³"
    }
    for part in parts:
        if (any(c in '<:"\\|?*' or ord(c) < 32 for c in part)
                or part.endswith((".", " ")) or part.split(".", 1)[0].upper() in reserved
                or len(part.encode("utf-16-le")) > 510):
            raise ValueError(f"unsupported Windows filename: {value}")
    return "/".join(parts)


def native(path):
    text = str(path.absolute())
    if os.name == "nt" and not text.startswith("\\\\?\\"):
        text = "\\\\?\\" + text
    return Path(text)


def write_json(path, value):
    native(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def prepare(name, archive, path):
    entries = {}
    for info in archive.infolist():
        if not info.is_dir():
            decoded = zip_name(info)
            if decoded in entries:
                raise ValueError(f"duplicate ZIP entry: {decoded}")
            entries[decoded] = info
    manifest_name = "mtime_manifest.json" if name == "w2-data" else "peiwen-data-v1/mtime_manifest.json"
    manifest_bytes = archive.read(entries[manifest_name])
    manifest = json.loads(manifest_bytes.decode("utf-8-sig"))
    rows, seen, encoded_names, changes = [], set(), 0, []
    for item in manifest["files"]:
        original = item["p"]
        relative_parts(original)
        local = portable_path(original)
        key = local.casefold()
        if key in seen:
            raise ValueError(f"duplicate or case-colliding destination: {local}")
        seen.add(key)
        if name == "w2-data":
            part = item["part"]
            if type(part) is not int or part not in (1, 2, 3, 4):
                raise ValueError("unexpected W2 partition")
            prefix = manifest["root"] + ("" if part == 1 else f" {part}")
        else:
            prefix = "peiwen-data-v1/data"
        source = f"{prefix}/{original}"
        info = entries[source]
        mode = info.external_attr >> 16
        if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
            raise ValueError(f"archive member is not an ordinary file: {source}")
        if type(item["size"]) is not int or item["size"] < 0 or info.file_size != item["size"]:
            raise ValueError(f"manifest size mismatch: {source}")
        if not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            raise ValueError("invalid SHA-256 in manifest")
        if type(item["mtime_ns"]) is not int:
            raise ValueError("original nanosecond mtime is required")
        target = f"{name}/{local}"
        record = {"dataset": name, "archive_member": source, "original_path": original,
                  "path": target, "size": item["size"], "sha256": item["sha256"],
                  "source_mtime_ns": item["mtime_ns"], "mtime_source": item.get("mtime_source", "source_manifest")}
        rows.append((info, record))
        encoded_names += info.filename != source
        if local != original:
            changes.append({"dataset": name, "original_path": original, "path": target,
                            "reason": "Windows filename: > replaced by fullwidth ＞"})
    for key in seen:
        if any(str(parent) in seen for parent in PurePosixPath(key).parents if str(parent) != "."):
            raise ValueError("file/directory name collision")
    with path.open("rb") as stream:
        archive_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    summary = {"dataset": name, "archive": str(path), "archive_sha256": archive_sha,
               "files": len(rows), "bytes": sum(record["size"] for _, record in rows),
               "unique_sha256": len({record["sha256"] for _, record in rows}),
               "decoded_filename_entries": encoded_names,
               "mtime_sources": dict(Counter(record["mtime_source"] for _, record in rows)),
               "path_changes": changes}
    readme_name = "使用说明.txt" if name == "w2-data" else "peiwen-data-v1/使用说明.txt"
    return {"zip": archive, "rows": rows, "manifest": manifest_bytes,
            "readme": archive.read(entries[readme_name]), "summary": summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--w2-zip", type=Path, required=True)
    parser.add_argument("--peiwen-zip", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    with ExitStack() as stack:
        plans = []
        for name, path in (("w2-data", args.w2_zip), ("peiwen-data", args.peiwen_zip)):
            archive = stack.enter_context(ZipFile(path))
            plans.append(prepare(name, archive, path.resolve()))
        summaries = [plan["summary"] for plan in plans]
        print(json.dumps({"preflight": summaries}, ensure_ascii=False), flush=True)
        if args.check_only:
            return
        if output.exists():
            raise ValueError("output already exists; use a fresh directory to avoid overwriting data")
        native(output).mkdir(parents=True)
        corpus = output / "corpus"
        native(corpus).mkdir()
        all_records = []
        for plan in plans:
            metadata = output / "metadata" / plan["summary"]["dataset"]
            native(metadata).mkdir(parents=True)
            native(metadata / "mtime_manifest.json").write_bytes(plan["manifest"])
            native(metadata / "使用说明.txt").write_bytes(plan["readme"])
            for info, record in plan["rows"]:
                destination = native(corpus.joinpath(*record["path"].split("/")))
                destination.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                count = 0
                with plan["zip"].open(info) as source, destination.open("xb") as target:
                    while block := source.read(1024 * 1024):
                        target.write(block)
                        digest.update(block)
                        count += len(block)
                if count != record["size"] or digest.hexdigest() != record["sha256"]:
                    raise ValueError(f"extracted content mismatch: {record['path']}")
                all_records.append(record)
                if len(all_records) % 500 == 0:
                    print(json.dumps({"extracted": len(all_records)}), flush=True)

        # Re-read the actual files and verify all content before restoring timestamps.
        for record in all_records:
            path = native(corpus.joinpath(*record["path"].split("/")))
            if path.is_symlink() or path.stat().st_size != record["size"]:
                raise ValueError("extracted file type or size changed")
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != record["sha256"]:
                    raise ValueError(f"on-disk checksum mismatch: {record['path']}")
        errors = []
        for record in all_records:
            path = native(corpus.joinpath(*record["path"].split("/")))
            original_ns = record["source_mtime_ns"]
            os.utime(path, ns=(path.stat().st_atime_ns, original_ns))
            actual_ns = path.stat().st_mtime_ns
            record["local_mtime_ns"] = actual_ns
            error = abs(actual_ns - original_ns)
            errors.append(error)
            if error > 1000:
                raise ValueError(f"filesystem mtime precision insufficient: {record['path']}")
        actual_paths = {str(p.relative_to(native(corpus))).replace("\\", "/")
                        for p in native(corpus).rglob("*") if p.is_file()}
        if actual_paths != {record["path"] for record in all_records}:
            raise ValueError("on-disk file inventory differs from source manifests")
        with native(output / "metadata" / "import-manifest.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
            for record in all_records:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        report = {"complete": True, "corpus_root": str(corpus), "datasets": summaries,
                  "files": len(all_records), "unique_sha256": len({r["sha256"] for r in all_records}),
                  "bytes": sum(r["size"] for r in all_records), "checksums_verified": len(all_records),
                  "mtime_restored": len(all_records), "mtime_max_error_ns": max(errors, default=0),
                  "mtime_exact": errors.count(0), "path_changes": [c for s in summaries for c in s["path_changes"]]}
        write_json(output / "import-report.json", report)
        print(json.dumps({"complete": True, "files": report["files"], "unique_sha256": report["unique_sha256"],
                          "mtime_max_error_ns": report["mtime_max_error_ns"],
                          "report": str(output / "import-report.json")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
