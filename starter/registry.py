import shutil
import tempfile
from pathlib import Path

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools import lock as candidate_lock


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    # 1. Cần phê duyệt tường minh và đúng phiên bản
    if approve is not True or version != "v1":
        raise ReleaseBlocked("Release cần approve=True và version v1")
    lock = Path(lock)
    gate_report = Path(gate_report)
    workspace = lock.parent.parent
    registry = workspace / "versions"

    # 2. Ứng viên và PREREG phải còn khớp lúc khóa
    try:
        locked = candidate_lock.verify(workspace, lock)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Khóa ứng viên không hợp lệ: {exc}") from exc

    # 3. Biên bản gate phải ACCEPT và khớp lock
    try:
        report = read_json(gate_report)
        lock_hash = file_hash(lock)
    except (OSError, ValueError) as exc:
        raise ReleaseBlocked("Không đọc được biên bản gate") from exc
    if (not isinstance(report, dict) or report.get("decision") != "ACCEPT" or report.get("exit_code") != 0
            or report.get("lock_hash") != lock_hash or report.get("cand_hash") != locked.get("cand_hash")
            or report.get("prereg_hash") != locked.get("prereg_hash")):
        raise ReleaseBlocked("Biên bản gate không ACCEPT hoặc không khớp lock")

    # 4-5. Chép ứng viên ra thư mục tạm, ghi lại checksum memory rồi chạy smoke trước khi đụng vào registry
    try:
        source = candidate_lock.candidate_path(workspace, locked["candidate"])
        with tempfile.TemporaryDirectory(dir=workspace) as folder:
            staged = Path(folder) / "v1"
            shutil.copytree(source, staged)
            state = read_json(staged / "state.json")
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(staged / "state.json", state)
            result = smoke(staged, workspace)
            if result.get("passed") != 3 or result.get("total") != 3:
                raise ReleaseBlocked(f"Smoke chưa đạt: {smoke_label(result)}")

            # 6. Tạo versions/v1 (đã có mà khác nội dung thì chặn), manifest rồi mới đổi ACTIVE
            target = registry / "v1"
            snapshot_hash = tree_hash(staged)
            if target.exists():
                if tree_hash(target) != snapshot_hash:
                    raise ReleaseBlocked("versions/v1 đã tồn tại với nội dung khác")
            else:
                registry.mkdir(parents=True, exist_ok=True)
                partial = registry / ".v1.partial"
                shutil.rmtree(partial, ignore_errors=True)
                shutil.copytree(staged, partial)
                partial.rename(target)
    except (OSError, KeyError, ValueError) as exc:
        if isinstance(exc, ReleaseBlocked):
            raise
        raise ReleaseBlocked(f"Không tạo được snapshot v1: {exc}") from exc

    write_json(registry / "v1.sha256.json", {"snapshot_hash": snapshot_hash})
    atomic_text(registry / "ACTIVE", "v1\n")
    return {"active": "v1", "smoke": smoke_label(result), "snapshot_hash": snapshot_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    registry_dir = Path(registry_dir)
    # Kiểm snapshot và state trước, rồi smoke; chỉ khi cả hai đạt mới đổi ACTIVE
    path, state = snapshot(registry_dir, to)
    result = smoke(path)
    if result.get("passed") != 3 or result.get("total") != 3:
        raise ReleaseBlocked(f"Smoke chưa đạt: {smoke_label(result)}")
    record = {"active": to, "smoke": smoke_label(result), "state_restored": True,
              "state_sha256": file_hash(path / "state.json"), "memory_sha256": state["memory_sha256"]}
    pointer = registry_dir / "ACTIVE"
    # Đã ở đúng đích thì không ghi lại con trỏ (chạy lặp vẫn an toàn)
    if not pointer.is_file() or pointer.read_text(encoding="utf-8").strip() != to:
        atomic_text(pointer, to + "\n")
    return record
