import json
import re
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if not isinstance(clusters, list):
        raise ValueError("clusters phải là danh sách")
    # Chỉ nhận cụm và evidence thuộc dev: val không bao giờ được đi vào proposer
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Chỉ nhận cụm thuộc dev")
        if any(not isinstance(item, dict) or item.get("split") != "dev" for item in cluster.get("evidence", [])):
            raise ValueError("Evidence phải thuộc dev")

    keep = ("suite", "passed", "attempt", "failed_tags")
    cards = []
    for cluster in clusters[:max(0, min(3, max_cards))]:
        events = [{name: item["event"][name] for name in keep if name in item.get("event", {})}
                  for item in cluster.get("evidence", [])]
        cards.append({"key": cluster["key"], "count": len(cluster["task_ids"]), "events": events})

    # Cấu hình v0: prompt, skill, memory (đọc nguyên byte để không phụ thuộc kiểu xuống dòng của hệ điều hành)
    config_dir = Path(config_dir)
    paths = ["system_prompt.md"] + sorted(f"skills/{item.name}" for item in (config_dir / "skills").glob("*.md"))         + ["memory.jsonl"]
    config = {rel: (config_dir / rel).read_bytes().decode("utf-8") for rel in paths if (config_dir / rel).is_file()}

    instruction = (
        "You improve a bugfix agent. Using only the dev failure cards and the current configuration, propose exactly "
        "one change as a single JSON object with the keys change_type (edit_prompt, add_skill or add_memory), "
        "target_file, content, target_cluster, hypothesis, predicted_delta_pp and predicted_token_change_pct."
    )
    payload = json.dumps({"split": "dev", "cards": cards, "config": config}, ensure_ascii=False, sort_keys=True)
    return [{"role": "system", "content": instruction}, {"role": "user", "content": payload}]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    out_dir = Path(out_dir)
    base_dir = Path(base_dir)
    target = proposal.target_file
    if not (target in ("system_prompt.md", "memory.jsonl") or re.fullmatch(r"skills/[\w-]+\.md", target)):
        raise ValueError("target_file ngoài bề mặt được sửa")
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    source = base_dir / target

    # Nội dung trước và sau của đúng một tệp
    before = source.read_bytes().decode("utf-8") if source.is_file() else ""
    if proposal.change_type == "edit_prompt":
        after = proposal.content
    elif proposal.change_type == "add_skill":
        if source.exists():
            raise ValueError("Skill đã tồn tại")
        after = proposal.content
    elif proposal.change_type == "add_memory":
        after = before + ("" if not before or before.endswith("\n") else "\n") + proposal.content.strip() + "\n"
    else:
        raise ValueError("change_type không hợp lệ")
    if after == before:
        raise ValueError("Thay đổi rỗng")

    try:
        shutil.copytree(base_dir, out_dir)
        destination = out_dir / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(after.encode("utf-8"))
        write_candidate_record(out_dir, proposal, before, after)
    except BaseException:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
