import json

from analyst.cli import main


def test_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANALYST_DATA_DIR", "state")
    monkeypatch.setenv("ANALYST_LOG_LEVEL", "INFO")
    monkeypatch.setenv("ANALYST_MAX_ARTIFACT_BYTES", "1024")
    source = tmp_path / "private.csv"
    source.write_text("sales\n1200")
    assert main(["init"]) == 0
    assert (tmp_path / "state" / "app.sqlite").exists()
    assert main(["ingest", str(source)]) == 0
    output = capsys.readouterr()
    record = json.loads(output.out)
    assert "private.csv" not in output.err
    assert json.loads(output.err.splitlines()[-1])["event"] == "input.stored"
    assert main(["verify", record["run_id"], record["artifact_id"]]) == 0
    assert json.loads(capsys.readouterr().out) == record


def test_bad_limit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANALYST_MAX_ARTIFACT_BYTES", "0")
    assert main(["init"]) == 1
