"""같은 폴더의 .env 파일을 읽어 환경변수로 넣습니다(이미 설정된 값은 그대로 둠)."""

import os
from pathlib import Path


def load_env(path: Path | None = None) -> None:
    path = path or Path(__file__).with_name(".env")
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip().strip('"').strip("'")
        if v:
            os.environ.setdefault(k.strip(), v)


load_env()
