"""Prepare a NEW directory for a paid replication. This operation itself is offline."""
import argparse
import json
from pathlib import Path
import shutil

from booking.freeze import verify, LOCKED

def prepare(target):
    verify()
    target = target.resolve()
    if target.is_relative_to(Path.cwd().resolve()):
        raise ValueError("Choose a new directory outside the published study")
    target.mkdir()
    sources = list(LOCKED) + ["freeze.json", "audit.py", "requirements-plots.txt"]
    for folder in ("analysis", "tests"):
        sources.extend(str(p) for p in Path(folder).glob("*.py"))
    for filename in sources:
        path = target / filename
        path.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(filename,path)
    # Preserve the already paid pilot, the selection record and the request numbering only.
    with open("evidence/billing.jsonl",encoding="utf-8") as ledger, (
        target/"evidence/billing.jsonl"
    ).open("x",encoding="utf-8") as new:
        for line in ledger:
            if json.loads(line)["stage"] in ("probe","pilot"):
                new.write(line)
    print("Replication directory prepared. No model requests were made.")
    print("Only the original development records have been carried forward.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target",type=Path)
    prepare(parser.parse_args().target)
