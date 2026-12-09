from dataclasses import dataclass
import json


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows: list[dict] = []

    # Mở tệp với encoding UTF-8; nếu tệp không tồn tại/không đọc được,
    # Python tự ném FileNotFoundError / PermissionError (đều kế thừa OSError).
    with open(path, "r", encoding="utf-8") as f:
        for line_num, raw_line in enumerate(f, start=1):
            stripped = raw_line.strip()
            # Bỏ qua các dòng trống hoặc chỉ chứa khoảng trắng
            if not stripped:
                continue

            # Parse JSON; nếu cú pháp sai, json.loads ném json.JSONDecodeError
            # (là lớp con của ValueError).
            record = json.loads(stripped)

            # Đảm bảo mỗi dòng JSONL là một JSON object (dict)
            if not isinstance(record, dict):
                raise ValueError(
                    f"Dòng {line_num}: kỳ vọng JSON object nhưng nhận {type(record).__name__}"
                )

            # Kiểm tra nghiêm ngặt trường 'split': thiếu hoặc khác 'dev' đều hủy toàn bộ lượt đọc
            if record.get("split") != "dev":
                raise SplitError(
                    f"Dòng {line_num}: split không hợp lệ ({record.get('split')!r}), yêu cầu 'dev'"
                )

            rows.append(record)

    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    # 1. Kiểm tra tham số đầu vào
    if min_size < 1:
        raise ValueError(f"min_size phải >= 1, nhận được: {min_size}")

    # Kiểm tra toàn bộ rows phải thuộc split 'dev' trước khi xử lý
    # (đảm bảo an toàn ngay cả khi rows được truyền trực tiếp mà không qua load_dev_trace)
    for idx, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("split") != "dev":
            bad_split = row.get("split") if isinstance(row, dict) else None
            raise SplitError(
                f"Phần tử thứ {idx} có split không hợp lệ ({bad_split!r}), yêu cầu 'dev'"
            )

    # 2. Mỗi dòng trace là một tác vụ. Chỉ lấy tác vụ trượt có failed_tags,
    #    khóa cụm là family:tag đầu tiên. Gom theo task_id duy nhất.
    grouped_tasks: dict[str, dict[str, dict]] = {}
    for row in rows:
        task_id = row.get("task_id")
        failed_tags = row.get("failed_tags")
        if row.get("passed") is not False or not task_id or not failed_tags:
            continue
        key = f"{row.get('family')}:{failed_tags[0]}"
        grouped_tasks.setdefault(key, {}).setdefault(task_id, row)

    # 3. Dựng Cluster tất định (sắp theo key và task_id), lọc theo kích thước + evidence
    clusters: list[Cluster] = []
    for key in sorted(grouped_tasks):
        tasks = grouped_tasks[key]
        unique_task_ids = sorted(tasks)
        if len(unique_task_ids) < min_size:
            continue

        # Evidence: event test_result thật của evaluator đã trượt, lấy nguyên từ trace
        evidence: list[dict] = []
        for tid in unique_task_ids:
            for event in tasks[tid].get("events", []):
                if (event.get("type") == "test_result" and event.get("suite") == "evaluator"
                        and event.get("passed") is False):
                    evidence.append({"task_id": tid, "split": "dev", "event": event})

        if len(evidence) < 2:
            continue

        clusters.append(
            Cluster(
                key=key,
                task_ids=unique_task_ids,
                evidence=evidence,
                hypothesis="",
                split="dev",
            )
        )

    return clusters