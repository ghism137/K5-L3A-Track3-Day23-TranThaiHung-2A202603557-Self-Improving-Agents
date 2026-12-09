# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from math import comb

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    def fail(message):
        raise EvidenceError(message)

    try:
        tasks = lock["tasks"]
        expected_ids = set(tasks)
        lock_values = {name: lock[name] for name in ("lock_hash", "base_hash", "cand_hash", "evaluator_hash",
                                                     "budget_hash")}
    except (KeyError, TypeError):
        fail("Lock thiếu tasks hoặc hash cần thiết")

    branches = {"v0": ("base", base, lock_values["base_hash"]), "v1": ("cand", cand, lock_values["cand_hash"])}
    identities = set()
    by_branch = {}
    for version, (label, rows, config_hash) in branches.items():
        if not isinstance(rows, list):
            fail(f"Nhánh {label} không phải danh sách")
        parsed = []
        for row in rows:
            try:
                parsed.append(TraceRow.from_dict(row))
            except (TypeError, ValueError, KeyError, AttributeError) as exc:
                fail(f"Dòng trace {label} không đúng hợp đồng: {exc}")
        ids = [row.task_id for row in parsed]
        # 1. Đúng tập task_id của lock, không thiếu, trùng hoặc thừa
        if len(ids) != len(set(ids)):
            fail(f"Nhánh {label} có task_id trùng")
        if set(ids) != expected_ids:
            fail(f"Nhánh {label} thiếu hoặc thừa task_id so với lock ({len(set(ids))}/{len(expected_ids)})")
        for row in parsed:
            entry = tasks[row.task_id]
            # 2. split và version
            if row.split != "val" or row.version != version:
                fail(f"Sai split hoặc version ở {row.task_id} ({label})")
            # 3. hash và metadata khớp lock
            if row.config_hash != config_hash:
                fail(f"config_hash của {row.task_id} ({label}) không khớp lock")
            if row.task_hash != entry.get("sha256") or row.family != entry.get("family")                     or row.protected != entry.get("protected"):
                fail(f"task_hash, family hoặc protected của {row.task_id} ({label}) không khớp lock")
            if (row.evaluator_hash != lock_values["evaluator_hash"] or row.budget_hash != lock_values["budget_hash"]
                    or row.lock_hash != lock_values["lock_hash"]):
                fail(f"evaluator_hash, budget_hash hoặc lock_hash của {row.task_id} ({label}) không khớp lock")
            # 4. usage.call_ids
            calls = row.usage.get("call_ids")
            if (not isinstance(calls, list) or not 1 <= len(calls) <= 3 or len(set(map(str, calls))) != len(calls)
                    or not all(isinstance(call, str) and call for call in calls)):
                fail(f"usage.call_ids của {row.task_id} ({label}) không hợp lệ")
            identities.add((row.mode, row.model, row.seed, row.run_id))
        by_branch[version] = {row.task_id: row for row in parsed}

    # 5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id)
    if len(identities) != 1:
        fail("Hai nhánh không cùng mode, model, seed và run_id")

    # 6. pair_order: cặp thứ i dùng 2i và 2i+1, i chẵn thì v0 chạy trước, i lẻ thì v1 chạy trước
    for i, task_id in enumerate(sorted(expected_ids)):
        first, second = ("v0", "v1") if i % 2 == 0 else ("v1", "v0")
        if by_branch[first][task_id].pair_order != 2 * i or by_branch[second][task_id].pair_order != 2 * i + 1:
            fail(f"pair_order của {task_id} sai thứ tự xen kẽ")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    before = {row["task_id"]: row["passed"] for row in base}
    after = {row["task_id"]: row["passed"] for row in cand}
    if len(before) != len(base) or set(before) != set(after):
        raise EvidenceError("Hai nhánh không cùng tập task_id")
    families = {row["task_id"]: row.get("family") for row in base}
    result = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for task_id in sorted(before):
        old, new = bool(before[task_id]), bool(after[task_id])
        if old and new:
            result["n11"] += 1
        elif not old and not new:
            result["n00"] += 1
        else:
            direction = "b" if new else "c"
            result[direction] += 1
            if direction == "c" and task_id in protected:
                result["c_protected"] += 1
            result["flips"].append({"task_id": task_id, "family": families[task_id], "direction": direction,
                                    "protected": task_id in protected})
    return result


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if any(type(value) is not int or value < 0 for value in (b, c)):
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(comb(m, i) for i in range(min(b, c) + 1))
    return min(1.0, 2 * tail / 2 ** m)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons = []
    gain = stats["b"] - stats["c"]
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b − c = {gain} thấp hơn ngưỡng tối thiểu {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt ngưỡng tối đa {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Bài protected bị làm hỏng {stats['c_protected']} vượt ngưỡng tối đa "
                       f"{prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng {stats['critical']} vượt ngưỡng tối đa {prereg['max_critical']}")
    if round(stats["token_increase_pct"], 9) > prereg["max_token_increase_pct"]:
        reasons.append(f"Token tăng {stats['token_increase_pct']:.2f} % vượt ngưỡng tối đa "
                       f"{prereg['max_token_increase_pct']} %")
    if prereg["require_significance"] and round(stats["p_value"], 12) > prereg["alpha"]:
        reasons.append(f"p = {stats['p_value']:.4f} lớn hơn alpha {prereg['alpha']}")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
