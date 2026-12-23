"""zip 打包（↔ FileCreator）：POSIX 路径、LF、UTF-8。"""
from __future__ import annotations

import zipfile
from pathlib import Path


def write_zip(zip_path: Path, files: dict[str, str | bytes]) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for arcname in sorted(files):
            data = files[arcname]
            if isinstance(data, str):
                data = data.replace("\r\n", "\n").encode("utf-8")
            name = arcname.replace("\\", "/").lstrip("/")
            info = zipfile.ZipInfo(name)
            info.date_time = (1980, 1, 1, 0, 0, 0)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    return zip_path
