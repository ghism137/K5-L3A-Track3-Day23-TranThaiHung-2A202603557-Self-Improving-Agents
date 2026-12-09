# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | Mode `mock` cho toàn bộ lượt chạy (dev, val, smoke), 0 USD, không gọi mạng. Model ghi trong trace là `qwen/qwen3-coder-30b-a3b-instruct`. Một lượt val theo cặp, seed 2311. |
| Lý do chọn ngưỡng trước val | Chọn trước khi có ứng viên và trước khi chạy val, giữ giá trị mẫu vì đều nằm trong khoảng cho phép. min_net_gain = 4: trên 40 cặp, 4 bài ròng tương đương +10 pp, đủ rõ để không nhầm với dao động nhỏ. max_broken = 2: tăng ròng có thể che việc làm hỏng một số bài đang đạt, nên giới hạn c. max_protected_broken = 0 và max_critical = 0 là giá trị cố định. max_token_increase_pct = 20: chặn kiểu cải thiện bằng cách nhồi thêm context. require_significance = false, alpha = 0,10: luôn báo p và CI nhưng không dùng p làm điều kiện, vì với 40 cặp một mức tăng nhỏ khó đạt p thấp. smoke_required = 3 là giá trị cố định. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không dùng `example_v1` và không sửa tay (`used_example` = false, `edited_by_human` = false trong `results/candidate.json`). Câu thêm vào do mình viết từ `issue.md` và source dev, có trợ lý AI hỗ trợ (khai ở `REFLECTION.md`, câu 4). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 1a2521fda407c3d2d9d1e7241dcd98d4f7c5d5caeae46599c37c349c60b9a28c |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10 pp |
| Dự đoán Δtoken | 10 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 14 / 4 / 6 / 16 |
| Hồi quy protected | 1 |
| Δpass | -5,00 pp |
| McNemar exact p | 0,7539 |
| Khoảng tin cậy 90 % | -17,50 đến 7,50 pp |
| Δtoken | 9,68 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Chỉ thêm một câu vào cuối `system_prompt.md`, nhắm cụm `moving_average:edge_window` (`dev-moving-average-67f4d2b7bd`, `dev-moving-average-e03ee8f35c`, `dev-moving-average-fb26dc304b`, cả 3 đều trượt). Vế "one mean for every full window including the last one": source cả 3 bài dùng `range(len(items)-window)` nên thiếu cửa sổ cuối. Vế "reject a window that is not positive or is longer than the input, even when the input is empty": `issue.md` của cả 3 bài ghi "Reject a nonpositive window and a window longer than the input, including empty input", còn source không có kiểm tra nào. Test công khai chỉ thử `[4, 2, 8]` với window 2 nên không bắt được lỗi biên. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT** (mã thoát 1), vi phạm 3 ngưỡng đã khóa: (1) tăng ròng b − c = 4 − 6 = −2, thấp hơn `min_net_gain` = 4; (2) c = 6, vượt `max_broken` = 2; (3) 1 bài protected bị làm hỏng, vượt `max_protected_broken` = 0. Các ngưỡng còn lại đạt: `critical` = 0 (ngưỡng 0), Δtoken +9,68 % (ngưỡng 20 %). `require_significance` tắt nên p = 0,7539 chỉ để báo cáo. Mọi ngưỡng được áp theo `PREREG.json` đã khóa trước ứng viên. |
| Δpass và Δtoken: dự đoán so với đo thật | Δtoken: dự đoán +10 %, đo +9,68 %, khớp (ước từ 460 token/tác vụ dev và khoảng 45 token của câu thêm vào). Δpass: dự đoán +10 pp, đo −5,00 pp (v0 20/40, v1 18/40), sai 15 pp và sai chiều. Dự đoán dựa trên giả định câu thêm vào sửa được khoảng 2/3 số bài của họ `moving_average` trên val, nhưng thực tế họ này vẫn 0/5 ở cả hai nhánh. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Có 10 bài đổi kết quả. **c = 6:** `normalize_name` 3 bài (`val-normalize-name-3840694b19` là bài protected, `-95239f00a4`, `-af7c3eb6af`), `merge_config` 1 (`val-merge-config-49cb7a0c98`), `parse_ts` 1 (`val-parse-ts-4d8fba89f8`), `round_money` 1 (`val-round-money-5f2bccfabe`). **b = 4:** `merge_config` 1, `normalize_name` 1, `paginate` 1, `round_money` 1. Theo họ (v0 → v1, mỗi họ 5 bài): `normalize_name` 4 → 2, `parse_ts` 4 → 3, `paginate` 4 → 5, `merge_config` 4 → 4, `round_money` 4 → 4. Họ mục tiêu `moving_average` **không có bài nào đổi** (0/5 → 0/5), `chunk` và `dedupe` cũng 0/5 → 0/5. Nghĩa là thay đổi không giúp họ được nhắm tới, nhưng đi kèm hồi quy ở các họ khác. Mình chưa có bằng chứng về cơ chế, chỉ mô tả những gì bảng flips cho thấy. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Chỉ 40 cặp, mỗi họ 5 bài, 8 bài protected, nên b = 4 và c = 6 là số nhỏ. CI 90 % là [−17,5; +7,5] pp, chứa 0 nên chưa đủ để nói v1 tệ hơn v0, nhưng cũng không có bằng chứng v1 tốt hơn. Mới chạy một lượt, một seed, mode mock tất định trên dữ liệu tự sinh, nên không đo được độ dao động giữa các lượt. Mình chỉ thử một ứng viên và khóa trước khi xem val, nên chưa có thiên lệch do chọn ứng viên theo điểm val. Nếu thử nhiều ứng viên rồi chọn bản cao nhất thì thiên lệch này sẽ xuất hiện và cần một tập riêng để kiểm lại. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO.** Giảng viên đo sau freeze trên cả v0 và ứng viên đã khóa. |
| Bước tiếp theo và cách kiểm chứng | Giữ `ACTIVE` ở v0 (đã diễn tập rollback: smoke 3/3, state khôi phục). Không viết lại ứng viên trên workspace này. Trên workspace mới: (1) xem trace dev/val của họ `moving_average` để hiểu vì sao câu thêm vào không đổi kết quả họ đó; (2) thử một ứng viên hẹp hơn (ví dụ một skill chỉ cho họ này, thay vì sửa prompt dùng chung cho mọi họ) để giảm hồi quy ở `normalize_name` và `parse_ts`; (3) giữ nguyên PREREG, khóa ứng viên trước khi chạy val, rồi kiểm chứng trên held-out hoặc lặp nhiều lượt để biết độ dao động. |
