"""Cache the reviewed outcome PDFs, reusing exact matches in Phase 2."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import requests
from filelock import FileLock
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .rbi import read, require

BASE = Path("docs/phase-4.3.4")
ROOT = Path("data/phase4/outcomes-v1")


def source(row, offline=True):
    digest = row["sha256"]
    require(len(digest)==64 and bytes.fromhex(digest).hex()==digest, "Invalid hash")
    target = ROOT / (digest+".pdf")
    old = Path("data/acquisition/objects") / target.name
    if target.exists() or old.exists():
        data = (target if target.exists() else old).read_bytes()
    else:
        require(not offline, "Missing PDF: "+row["id"])
        url = row["url"]
        require(url.startswith(("https://sansad.in/","https://www.indiabudget.gov.in/",
                                "https://censusindia.gov.in/")),url)
        with requests.Session() as session:
            session.mount("https://",HTTPAdapter(max_retries=Retry(total=2,backoff_factor=1,
                          status_forcelist=(429,502,503,504))))
            with session.get(url,stream=True,timeout=(10,30),allow_redirects=False) as response:
                require(response.status_code==200, f"{url}: {response.status_code}")
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    require(len(data)<=5*1024**2, "Oversize PDF")
    require(data.startswith(b"%PDF") and sha256(data).hexdigest()==digest,row["id"])
    if not target.exists() and not offline:
        temp = target.with_suffix(".part")
        temp.write_bytes(data)
        temp.replace(target)
    return bytes(data)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline",action="store_true")
    args = parser.parse_args()
    ROOT.mkdir(exist_ok=True,parents=True)
    with FileLock(str(ROOT/"writer.lock"),timeout=0), ThreadPoolExecutor(3) as pool:
        sizes = list(pool.map(lambda row:len(source(row,args.offline)),read(BASE/"sources.csv")))
        print(len(sizes),"verified PDFs,",sum(sizes),"bytes")
