"""Regression coverage for overloaded entrypoints and mixed C/C++ artifacts."""

import json
import shutil
import subprocess
import sys
from dataclasses import replace

import pytest

from component_method.component_build.extraction.service import (
    normalize_extraction_result,
)
from component_method.languages.agent_contract import annotate_component_members
from component_method.languages.contracts import (
    ArtifactFile,
    ComponentArtifact,
    Entrypoint,
    ProcessResult,
    SmokeCase,
)
from component_method.languages.registry import default_registry
from component_method.workflow.experiment_common import _declared_entrypoints


def reader():
    pytest.importorskip("clang.cindex")
    header = '''#pragma once
extern "C" int ini_parse(const char *);
class INIReader {
public:
    int value;
    INIReader(const char *path) : value(ini_parse(path)) {}
    INIReader(const char *data, int size) : value(size) {}
};
'''
    # A C++ keyword as a local identifier ensures parsing and compilation both use C.
    source = 'int ini_parse(const char *path) { int class = 7; return class; }\n'
    name = "INIReader::INIReader"
    return ComponentArtifact("cpp", "cpp@1", (
        ArtifactFile("include/reader.hpp", header, "header"), ArtifactFile("src/ini.c", source),
    ), (
        Entrypoint("constructor", name, "INIReader(const char *path)"),
        Entrypoint("constructor", name, "INIReader(const char *data, int size)"),
    ), runtime={"standard": "c++17"})


def test_overload_ids_roundtrip_and_review(tmp_path):
    artifact = reader()
    backend = default_registry().resolve({"language": "cpp"}).single()
    assert not backend.validate_artifact(artifact)
    first, second = artifact.entrypoints
    assert first.entrypoint_id != second.entrypoint_id
    assert ComponentArtifact.from_json(artifact.to_json()) == artifact
    header = artifact.files[0]
    (tmp_path / "include").mkdir()
    (tmp_path / header.path).write_text(header.content)
    unit = backend.extract_units(header.path, header.content)[0]
    component = {
        "status": "draft_ready", "summary": "Read INI files", "artifact": artifact.to_json(),
        "members": [{"file_id": header.path, "unit_key": unit.unit_key}],
        "evidence": [{"file_id": header.path, "line_start": 3, "line_end": 8, "claim": "Reader class"}],
    }
    rows = component["artifact"]["entrypoints"]
    for row in rows:
        row.pop("metadata")
        row["entrypoint_id"] = row["qualified_name"]
    rows.reverse()
    draft, = normalize_extraction_result(
        {"status": "ready", "components": [component]}, strategy="test",
        output_dir=tmp_path / "result", workspace_root=tmp_path,
    )
    assert draft.artifact.entrypoints == (second, first)
    assert [row["name"] for row in draft.entrypoints] == [second.entrypoint_id, first.entrypoint_id]
    assert _declared_entrypoints(component) == {first.entrypoint_id, second.entrypoint_id}
    annotated = annotate_component_members(component, backend, tmp_path)
    assert [row["entrypoint_id"] for row in annotated["artifact"]["entrypoints"]] == [
        second.entrypoint_id, first.entrypoint_id,
    ]
    with pytest.raises(ValueError, match="ambiguous entrypoint"):
        backend.canonical_entrypoint_id(artifact, first.qualified_name)


def test_duplicate_declarations_are_not_overloads():
    artifact = reader()
    backend = default_registry().resolve({"language": "cpp"}).single()
    first, second = artifact.entrypoints
    alias = replace(first, metadata={"entrypoint_id": "alias"})
    for entries in ((first, first), (first, alias), (first, replace(second, metadata=first.metadata))):
        with pytest.raises(ValueError, match="duplicate entrypoint"):
            backend.resolve_entrypoints(replace(artifact, entrypoints=entries))


@pytest.mark.skipif(not all(shutil.which(tool) for tool in ("gcc", "g++", "nm")), reason="needs GNU toolchain")
def test_mixed_c_cpp_driver_traces_only_called_constructor(tmp_path):
    artifact = reader()
    backend = default_registry().resolve({"language": "cpp"}).single()
    (tmp_path / "compile_commands.json").write_text(json.dumps([
        {"directory": str(tmp_path), "file": "src/ini.c", "arguments": ["gcc", "-std=c11", "src/ini.c"]},
    ]))
    backend.set_repository(tmp_path)
    assert not backend.validate_artifact(artifact)
    first, second = artifact.entrypoints
    smoke = ArtifactFile("smoke.cpp", '#include "reader.hpp"\nint main() { return INIReader("file").value != 7; }\n')
    assert backend.runtime_flags("smoke.cpp") == []
    case = SmokeCase("reader", first.entrypoint_id, (smoke,),
                     expected_paths=({"entrypoint_id": second.entrypoint_id},))
    invocation = backend.prepare_smoke(artifact, case, tmp_path)
    # Run only the fixed fixtures above, mapping the driver's container mounts to tmp_path.
    (tmp_path / "work").mkdir()
    driver = (tmp_path / "driver/run.py").read_text()
    for mount in ("work", "artifact", "smoke", "driver", "repository"):
        driver = driver.replace(f"'/{mount}", f"'{tmp_path}/{mount}").replace(f"-I/{mount}", f"-I{tmp_path}/{mount}")
    result = subprocess.run([sys.executable, "-I", "-c", driver], capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    observations = backend.parse_observations(invocation, ProcessResult(0, result.stdout, result.stderr))
    assert {o.entrypoint_id: o.executed for o in observations} == {
        first.entrypoint_id: True, second.entrypoint_id: False,
    }
