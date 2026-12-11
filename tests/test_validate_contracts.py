import hashlib
import json
import shutil

import pytest

from scripts import validate_contracts


@pytest.fixture
def package(tmp_path, monkeypatch):
    package = tmp_path / "nameservice"
    shutil.copytree(validate_contracts.CONTRACTS_ROOT / package.name, package)
    monkeypatch.setattr(validate_contracts, "ROOT", tmp_path)
    return package


def test_manifest_checks_the_exact_utf8_source_bytes(package):
    manifest = package / "contract-bundle.json"
    payload = json.loads(manifest.read_text())
    entry = payload["contracts"][0]
    source = package / entry["path"]
    source_bytes = source.read_bytes().replace(b"\n", b"\r\n")
    source.write_bytes(source_bytes)

    with pytest.raises(SystemExit):
        validate_contracts.validate_manifest(package, [source])

    entry["sha256"] = hashlib.sha256(source_bytes).hexdigest().upper()
    manifest.write_text(json.dumps(payload))
    validate_contracts.validate_manifest(package, [source])


@pytest.mark.parametrize("schema_version", [True, 1.0])
def test_manifest_requires_integer_schema_version(package, capsys, schema_version):
    manifest = package / "contract-bundle.json"
    payload = json.loads(manifest.read_text())
    payload["schema_version"] = schema_version
    manifest.write_text(json.dumps(payload))

    with pytest.raises(SystemExit):
        validate_contracts.validate_manifest(package, list(package.glob("src/con_*.py")))

    assert "must use schema_version 1" in capsys.readouterr().err


def test_manifest_rejects_reusing_source_for_two_deployments(package, capsys):
    manifest = package / "contract-bundle.json"
    payload = json.loads(manifest.read_text())
    entry = payload["contracts"][0]
    payload["contracts"].append(
        {**entry, "name": "con_nameservice_copy", "role": "copy", "deploy_order": 20}
    )
    manifest.write_text(json.dumps(payload))

    with pytest.raises(SystemExit):
        validate_contracts.validate_manifest(package, list(package.glob("src/con_*.py")))

    assert "path duplicates" in capsys.readouterr().err


def test_manifest_roles_are_unique_for_deployment_tools(package, capsys):
    manifest = package / "contract-bundle.json"
    payload = json.loads(manifest.read_text())
    entry = payload["contracts"][0]
    other_source = package / "src/con_nameservice_copy.py"
    shutil.copyfile(package / entry["path"], other_source)
    payload["contracts"].append(
        {
            **entry,
            "name": other_source.stem,
            "path": other_source.relative_to(package).as_posix(),
            "deploy_order": 20,
        }
    )
    manifest.write_text(json.dumps(payload))

    with pytest.raises(SystemExit):
        validate_contracts.validate_manifest(package, list(package.glob("src/con_*.py")))

    assert "role duplicates" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("default_chi", 0),
        ("default_chi", True),
        ("default_chi", "1000"),
        ("deploy_default", "false"),
        ("deploy_default", 0),
    ],
)
def test_manifest_checks_optional_deployment_fields(package, capsys, field, value):
    manifest = package / "contract-bundle.json"
    payload = json.loads(manifest.read_text())
    payload["contracts"][0][field] = value
    manifest.write_text(json.dumps(payload))

    with pytest.raises(SystemExit):
        validate_contracts.validate_manifest(package, list(package.glob("src/con_*.py")))

    assert f".{field} must be" in capsys.readouterr().err


def test_layout_requires_a_tests_directory(package, capsys):
    tests_dir = package / "tests"
    tests_dir.rename(package / "test-backup")
    tests_dir.touch()

    with pytest.raises(SystemExit):
        validate_contracts.validate_layout(package)

    assert "tests/ must be a directory" in capsys.readouterr().err
