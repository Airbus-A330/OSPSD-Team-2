"""Exercise the same authenticated API smoke check used by the image build."""

from pathlib import Path

from scripts.check_container import check_api


def test_container_api_smoke_check(tmp_path: Path) -> None:
    check_api(tmp_path)
