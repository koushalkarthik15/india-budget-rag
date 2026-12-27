# Gates: verify local artifacts
From repository root in PowerShell:
```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -I _tools/links.py
if ($LASTEXITCODE) { throw 'Check links' }
& $py -I _tools/check.py
if ($LASTEXITCODE) { throw 'Check artifacts' }
& $py -B -m pytest -q tests -p no:cacheprovider
```
Checks require local data, not just a clone. The first failed stage stops
the run; ignore later verdicts from older runs. A numbered invocation is
diagnostic only. Rerun all after any change. Verdicts cover only named
checks, never release, OCR accuracy or permission to advance. Missing
evidence is a stop, not permission to replace a freeze.
