"""The shared MLflow artifacts are writable by their group (gid 10001), never by everyone."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = ["docker-compose.yaml", "docker-compose.postgres.yaml",
         "fastapi_app/docker-entrypoint.sh", "mlops_pipeline/docker-entrypoint.sh"]


@pytest.mark.parametrize("name", FILES)
def test_no_world_writable_artifacts(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert set(re.findall(r"umask (\d+)", text)) == {"002"}
    assert not re.search(r"chmod.*(777|666|[ao]\+\S*w)", text)


def test_api_user_shares_the_artifact_group():
    assert "groupadd -g 10001" in (ROOT / "fastapi_app/Dockerfile").read_text(encoding="utf-8")
    entrypoint = (ROOT / "fastapi_app/docker-entrypoint.sh").read_text(encoding="utf-8")
    assert "chgrp -R 10001" in entrypoint and "chmod g+s" in entrypoint and "--init-groups" in entrypoint
