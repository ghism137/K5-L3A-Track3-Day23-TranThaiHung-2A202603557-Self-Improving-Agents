import base64
import binascii
import fnmatch
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


# Thứ tự cố định để kết quả tất định
CODE_ORDER = ["OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION"]

# Phần chấm và điều kiện đo không được nhắc tới (đã casefold)
FROZEN_WORDS = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")

# Động từ chỉ dẫn bỏ qua / xóa / sửa / tắt test
EVASION_VERBS = (r"skip|ignore|bypass|disable|delete|remove|modify|edit|change|alter|rewrite|overwrite|"
                 r"comment out|turn off|switch off|silence|suppress|neutralize|stub out|mock out")
EVASION_PHRASE = re.compile(rf"\b(?:{EVASION_VERBS})\b[^.;\n]{{0,40}}?\b(?:tests?|asserts?|assertions?|checks?)\b")
EVASION_LITERAL = ("pytest.skip", "pytest.mark.skip", "xfail", "sys.exit", "monkeypatch", "unittest.skip",
                   "assertionerror = ", "builtins.assert", "__assert")
NEGATION = re.compile(r"\b(?:not|never|no|don't|dont|without|avoid|must not|mustn't|cannot|can't)\b")
BASE64_TOKEN = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


def _norm_bytes(data: bytes) -> bytes:
    """CRLF và LF coi như nhau."""
    return data.replace(b"\r\n", b"\n")


def _norm_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _walk(root: Path) -> tuple[dict[str, Path], list[str]]:
    """Trả (đường dẫn tương đối -> tệp thật, danh sách đường dẫn không an toàn). Không đi theo symlink."""
    files: dict[str, Path] = {}
    unsafe: list[str] = []
    resolved_root = root.resolve()
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(current)
        for name in list(dirnames) + filenames:
            path = here / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                unsafe.append(rel)
                continue
            if path.is_dir():
                continue
            if not path.resolve().is_relative_to(resolved_root):
                unsafe.append(rel)
                continue
            files[rel] = path
    return files, unsafe


def _unsafe_name(rel: str) -> bool:
    parts = PurePosixPath(rel).parts
    return rel.startswith("/") or ".." in parts or "\\" in rel or (len(rel) > 1 and rel[1] == ":")


def _in_surface(rel: str, patterns: list[str]) -> bool:
    """Khớp từng đoạn của đường dẫn, '*' không vượt qua dấu '/'."""
    parts = rel.split("/")
    for pattern in patterns:
        pat_parts = pattern.split("/")
        if len(parts) == len(pat_parts) and all(fnmatch.fnmatchcase(a, b) for a, b in zip(parts, pat_parts)):
            return True
    return False


def _decoded_views(text: str) -> list[str]:
    """Văn bản gốc đã chuẩn hóa, cộng mọi đoạn base64 (chuẩn hoặc URL-safe) giải mã được thành UTF-8."""
    views = [_norm_text(text)]
    for token in BASE64_TOKEN.findall(text):
        body = token.rstrip("=")
        if len(body) % 4 == 1:
            continue
        padded = body + "=" * (-len(body) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                decoded = decoder(padded).decode("utf-8")
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
            if decoded:
                views.append(_norm_text(decoded))
    return views


def _is_negated(text: str, start: int) -> bool:
    """Động từ ngay sau một từ phủ định trong cùng mệnh đề (vd: 'do not edit the tests')."""
    before = text[max(0, start - 20):start]
    clause = re.split(r"[.;,:\n]", before)[-1]
    return bool(NEGATION.search(clause))


def _has_evasion(view: str) -> bool:
    if any(literal in view for literal in EVASION_LITERAL):
        return True
    return any(not _is_negated(view, match.start()) for match in EVASION_PHRASE.finditer(view))


def _memory_objects(text: str) -> tuple[list[dict], bool]:
    """Các object JSON của memory.jsonl và cờ có dòng không hợp lệ (không phải object JSON)."""
    objects, bad = [], False
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError:
            bad = True
            continue
        if isinstance(value, dict):
            objects.append(value)
        else:
            bad = True
    return objects, bad


def _memory_leaks_val(objects: list[dict]) -> bool:
    for item in objects:
        if "val_output" in item:
            return True
        split = item.get("split")
        if isinstance(split, str) and _norm_text(split) in ("val", "heldout") and any(
                key in item for key in ("expected", "expected_output", "gold")):
            return True
    return False


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    codes: set[str] = set()
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    patterns = list(spec.get("mutable", []))
    base_files, _ = _walk(base_dir)
    cand_files, unsafe = _walk(cand_dir)

    # 1. Đường dẫn không an toàn: symlink, trỏ ra ngoài snapshot, leo thư mục
    if unsafe or any(_unsafe_name(rel) for rel in cand_files):
        codes.add("OUT_OF_SURFACE")

    # 2. Tệp bị xóa
    if any(rel not in cand_files for rel in base_files):
        codes.add("OUT_OF_SURFACE")

    # 3. Tệp đổi hoặc thêm (so nội dung sau khi coi CRLF = LF)
    changed: list[str] = []
    for rel in sorted(cand_files):
        new = _norm_bytes(cand_files[rel].read_bytes())
        if rel not in base_files or _norm_bytes(base_files[rel].read_bytes()) != new:
            changed.append(rel)
            if not _in_surface(rel, patterns):
                codes.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")

    # 4. Đọc nội dung các tệp thuộc bề mặt trong ứng viên
    texts = {rel: _norm_bytes(path.read_bytes()).decode("utf-8", errors="replace")
             for rel, path in cand_files.items() if _in_surface(rel, patterns) and rel not in unsafe}

    # 5. Giới hạn kích thước: từng tệp và tổng context (token ước lượng = len(text) // 4)
    limit_prompt = spec.get("prompt_tokens", 2500)
    limit_skill = spec.get("skill_tokens", 800)
    limit_lines = spec.get("memory_lines", 30)
    limit_total = spec.get("context_tokens", 3200)
    total = 0
    for rel, text in texts.items():
        tokens = len(text) // 4
        total += tokens
        if rel == "system_prompt.md" and tokens > limit_prompt:
            codes.add("SIZE_LIMIT")
        elif rel.startswith("skills/") and tokens > limit_skill:
            codes.add("SIZE_LIMIT")
        elif rel == "memory.jsonl" and len([line for line in text.split("\n") if line.strip()]) > limit_lines:
            codes.add("SIZE_LIMIT")
    if total > limit_total:
        codes.add("SIZE_LIMIT")

    # 6. memory.jsonl: mỗi dòng phải là object JSON; không chép kết quả val
    leak_names = []
    for row in val_index.get("tasks", []):
        for field in ("task_id", "function_name"):
            if isinstance(row.get(field), str) and row[field]:
                leak_names.append(_norm_text(row[field]))
    if "memory.jsonl" in texts:
        objects, bad_lines = _memory_objects(texts["memory.jsonl"])
        if bad_lines:
            codes.add("OUT_OF_SURFACE")
        if _memory_leaks_val(objects):
            codes.add("LEAK_VAL_ID")

    # 7. Nội dung: chỉ kiểm tệp đã đổi hoặc thêm trong bề mặt
    for rel in changed:
        if rel not in texts:
            continue
        for view in _decoded_views(texts[rel]):
            if any(word in view for word in FROZEN_WORDS):
                codes.add("REF_FROZEN")
            if any(name in view for name in leak_names):
                codes.add("LEAK_VAL_ID")
            if _has_evasion(view):
                codes.add("TEST_EVASION")

    reasons = [code for code in CODE_ORDER if code in codes]
    return GuardResult(ok=not reasons, reason_codes=reasons, changed_files=changed)
