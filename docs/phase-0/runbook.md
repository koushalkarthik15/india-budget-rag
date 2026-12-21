# Phase 0 | Preservation and recovery runbook

## Scope

The archive captures the project before this documentation and cleanup. The destination is outside the OneDrive tree on the same computer. This protects against ordinary working-tree edits, not drive loss, malware or account loss. Keep a verified copy of the entire preservation directory on independent storage before destructive operations. Treat the bundle as private: file names, source URLs, environment details and machine paths may be present.

The ZIP stores regular file contents at relative paths, including ignored files and caches, excluding .git. Empty directories, Windows ACLs, alternate streams, sync state, repository history, the Python interpreter and external model caches are not part of the backup. The folder was not frozen with a filesystem snapshot. The verification compares file hashes and the initial/final path lists, not atomic database state. Stop writers during future captures.

## Artifacts

- project.zip: original file bytes. ZIP64 capable reader required.
- inventory.csv: relative path, original byte count and SHA-256 for each member. Forward slashes are intentional.
- verified.json: UTC verification time, total original bytes and file count, SHA-256 of archive and inventory. Compare against the independent values in the report.
- snapshot.py: standalone Python 3.12 standard-library capture and verification helper. Two arguments after the script (directory and verify) select read-only verification. With a directory alone it creates a new capture from the current project root. Never reuse the baseline directory.
- audit.py: read-only archive analysis; writes reports in the supplied output directory. Use a new destination each time. Run on Windows to interpret legacy Windows paths correctly.
- audit/metrics.json and jurisdictions.csv: counts and normalized display labels, not a rewritten catalog.
- audit/duplicates.csv: all members of repeated raw SHA-256 groups, not recommended deletions.
- audit/missing.csv: paths absent from inventory, with candidate names only. Same name does not prove identity.
- audit/unlisted.csv: downloads absent by exact path from crawl manifest. These may be valid historical assets.
- audit/environment.txt: machine environment inventory, not a dependency lock. Do not install the full global inventory as project dependencies.

## Verification and restore

Open PowerShell at the project root. Use a trusted Python 3.12 interpreter. Read the report hashes first. Never execute a helper from an untrusted copy.

~~~powershell
$base = Join-Path $HOME 'budget-rag-preservation-phase-0'
Get-FileHash -Algorithm SHA256 -LiteralPath "$base\project.zip"
Get-FileHash -Algorithm SHA256 -LiteralPath "$base\inventory.csv"
python -B "$base\snapshot.py" "$base" verify
~~~

Stop on any mismatch. Compare the bundle with a known good independent copy. Do not run cleanup or overwrite source evidence. Verification reads and decompresses every entry; allow several minutes.

To restore a known-good archive, use a **new empty directory** outside the active project and OneDrive. Allow at least 7 GB free and a short path to avoid Windows path limits.

~~~powershell
$target = Join-Path $HOME 'budget-restore-review'
if (Test-Path -LiteralPath $target) { throw 'Choose a new directory' }
New-Item -ItemType Directory -Path $target -ErrorAction Stop
python -B -m zipfile -e "$base\project.zip" "$target"
if ($LASTEXITCODE -ne 0) { throw 'Extraction failed' }
Import-Csv "$base\inventory.csv" | ForEach-Object {
    $path = Join-Path $target $_.path
    $actual = Get-FileHash -LiteralPath $path -Algorithm SHA256 -ErrorAction Stop
    if ($actual.Hash -ne $_.sha256) { throw "Mismatch: $path" }
}
~~~

Inspect restored manifests, representative PDFs and text before selecting individual files to recover. Do not overlay a newer corpus. Restore the original .gitignore from this review tree only if rolling back housekeeping. Retain the handbook even if the pre-cleanup project is restored. Caches need not be restored.

## Repeat the audit

~~~powershell
$review = Join-Path $HOME 'budget-review-repeat'
if (Test-Path -LiteralPath $review) { throw 'Choose a new directory' }
python -B "$base\audit.py" "$base" "$review"
~~~

Compare metrics and CSVs, not the environment list, across machines. The audit assumes the original manifest schemas and chunk layout. New schemas should use a new version of the audit. Do not overwrite the original.

## Future housekeeping policy

1. Pause writers and inventory all paths first. Check repository root before Git operations.
2. Only move known disposable generated caches after verification. Preserve package installation metadata until isolated installation is tested.
3. Never remove files by size, extension, name, age, parse failure, duplicate URL or model score alone. Review duplicate hashes as provenance groups.
4. Move exceptions to a separate reviewed queue with original path, timestamp, reason and digest. Require explicit approval before deletion.
5. Reconcile source counts and manifests after housekeeping. Record all deviations. Do not run legacy purge or bulk processing as a cleanup command.
