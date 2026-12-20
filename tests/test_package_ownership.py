"""One owner per deployed name, including any checked-out product bundles."""

import json
from pathlib import Path


def test_unique_contract_owners():
    library = Path(__file__).resolve().parents[1]
    manifests = sorted(library.glob("contracts/*/contract-bundle.json"))
    manifests.extend(sorted(library.parent.glob("xian-*/contract-bundle.json")))
    owners = {}
    for manifest in manifests:
        for contract in json.loads(manifest.read_text())["contracts"]:
            owner = owners.setdefault(contract["name"], manifest)
            assert owner == manifest, f"{contract['name']} already belongs to {owner}"
