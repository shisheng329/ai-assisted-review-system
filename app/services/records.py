from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5


RECORD_KEY_NAMESPACE = uuid5(NAMESPACE_URL, "ai-assisted-review-system/v2/record-key")


def make_record_key(data_file_id: int, row_index: int) -> str:
    identity = f"data-file:{int(data_file_id)}:row:{int(row_index)}"
    return str(uuid5(RECORD_KEY_NAMESPACE, identity))