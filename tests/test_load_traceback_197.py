"""A load failure shows where the agent crashed under debug (gh #197).

``--traceback`` / ``LANGSTAGE_DEBUG`` / toml ``debug = true`` showed the crash location
only for a turn-time error (#83). An import-time error printed just ``KeyError:
'api_base'``. Now the traceback follows the error line on stderr, and the JSON verdict
and the stdio ``error`` frame carry a ``traceback`` field. With debug off, nothing
changes.
"""
import json
import os
import subprocess
import sys

import pytest


@pytest.fixture
def project(tmp_path):
    (tmp_path / "helpers").mkdir()
    (tmp_path / "helpers" / "cfg.py").write_text(
        'def settings():\n    return {"model": "x"}["api_base"]\n', encoding="utf-8"
    )
    (tmp_path / "my_agent.py").write_text(
        "from helpers.cfg import settings\nSETTINGS = settings()\ngraph = None\n",
        encoding="utf-8",
    )
    return tmp_path


def _run(project, args, *, env_debug=None, toml_debug=False, stdin=None):
    toml = 'debug = true\n' if toml_debug else ""
    toml += '[agent]\nspec = "my_agent.py:graph"\n'
    (project / "langstage.toml").write_text(toml, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("LANGSTAGE_DEBUG", "DEEPAGENT_DEBUG")}
    env["LANGSTAGE_CONFIG_HOME"] = str(project / "_home")
    env["PYTHONIOENCODING"] = "utf-8"
    if env_debug:
        env["LANGSTAGE_DEBUG"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "langstage_vscode", *args],
        cwd=project, env=env, input=stdin, capture_output=True, text=True,
        encoding="utf-8", timeout=120, check=False,
    )


LOCATION = 'helpers' + os.sep + 'cfg.py", line 2'


def test_message_flag(project):
    r = _run(project, ["--traceback", "--message", "hi"])
    assert r.returncode == 1
    assert "error: failed to load agent" in r.stderr and LOCATION in r.stderr
    assert r.stdout == ""


def test_selfcheck_json_toml_debug(project):
    r = _run(project, ["--selfcheck", "--json"], toml_debug=True)
    assert r.returncode == 1
    verdict = json.loads(r.stdout.strip().splitlines()[-1])
    assert verdict["ok"] is False and LOCATION in verdict["traceback"]


def test_selfcheck_text(project):
    r = _run(project, ["--traceback", "--selfcheck"])
    assert "FAIL: " in r.stderr and LOCATION in r.stderr


def test_stdio_frame_env_debug(project):
    r = _run(project, [], env_debug=True, stdin='{"type":"shutdown"}\n')
    assert r.returncode == 1
    frame = json.loads(r.stdout.strip().splitlines()[-1])
    assert frame["type"] == "error" and LOCATION in frame["traceback"]
    assert LOCATION in r.stderr


def test_debug_off_is_unchanged(project):
    r = _run(project, [], stdin='{"type":"shutdown"}\n')
    frame = json.loads(r.stdout.strip().splitlines()[-1])
    assert "traceback" not in frame
    assert "Traceback" not in r.stderr
    r = _run(project, ["--selfcheck", "--json"])
    assert "traceback" not in json.loads(r.stdout.strip().splitlines()[-1])
