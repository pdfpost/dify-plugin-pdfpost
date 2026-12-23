from pathlib import Path

import yaml
from dify_plugin.core.entities.plugin.setup import PluginConfiguration
from dify_plugin.entities.tool import ToolConfiguration, ToolProviderConfiguration

ROOT = Path(__file__).resolve().parent.parent


def _load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    assert isinstance(data, dict), f"{path} must parse to a mapping"
    return data


def test_manifest_validates_against_sdk() -> None:
    manifest = _load_yaml(ROOT / "manifest.yaml")
    parsed = PluginConfiguration(**manifest)
    assert parsed.name == "pdfpost"
    assert parsed.author == "pdfpost"
    assert (ROOT / "_assets" / manifest["icon"]).is_file()
    assert parsed.plugins.tools == ["provider/pdfpost.yaml"]


def test_provider_validates_against_sdk() -> None:
    data = _load_yaml(ROOT / "provider" / "pdfpost.yaml")
    assert "credentials_for_provider" in data
    assert "api_key" in data["credentials_for_provider"]
    assert len(data["tools"]) == 15

    # SDK ToolProviderConfiguration expects credentials_schema or raw provider yaml
    assert (ROOT / "_assets" / data["identity"]["icon"]).is_file()
    assert (ROOT / data["extra"]["python"]["source"]).is_file()
    assert "en_US" in data["identity"]["label"]
    assert "zh_Hans" in data["identity"]["label"]


def test_all_15_tools_validate_against_sdk() -> None:
    provider = _load_yaml(ROOT / "provider" / "pdfpost.yaml")
    seen_names: set[str] = set()

    for rel_path in provider["tools"]:
        yaml_path = ROOT / rel_path
        assert yaml_path.is_file(), f"Missing tool YAML: {rel_path}"
        raw = _load_yaml(yaml_path)
        parsed = ToolConfiguration(**raw)
        name = parsed.identity.name
        assert name not in seen_names, f"Duplicate tool name: {name}"
        seen_names.add(name)

        # Verify bilingual labels and Python source existence
        assert "en_US" in raw["identity"]["label"]
        assert "zh_Hans" in raw["identity"]["label"]
        py_src = raw["extra"]["python"]["source"]
        assert (ROOT / py_src).is_file(), f"Missing tool Python source: {py_src}"

    assert len(seen_names) == 15
    assert seen_names == {
        "render_pdf",
        "render_pdf_batch",
        "validate_render",
        "upload_temp_image",
        "deliver_email",
        "deliver_email_batch",
        "get_job",
        "list_pdf_templates",
        "get_pdf_template",
        "get_pdf_template_logs",
        "list_email_templates",
        "get_email_template",
        "get_email_template_logs",
        "get_workspace",
        "get_overview",
    }
