# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | _(điền)_ |
| Lý do chọn ngưỡng trước val | Chọn trước khi có ứng viên và trước khi chạy val, giữ giá trị mẫu vì đều nằm trong khoảng cho phép. min_net_gain = 4: trên 40 cặp, 4 bài ròng tương đương +10 pp, đủ rõ để không nhầm với dao động nhỏ. max_broken = 2: tăng ròng có thể che việc làm hỏng một số bài đang đạt, nên giới hạn c. max_protected_broken = 0 và max_critical = 0 là giá trị cố định. max_token_increase_pct = 20: chặn kiểu cải thiện bằng cách nhồi thêm context. require_significance = false, alpha = 0,10: luôn báo p và CI nhưng không dùng p làm điều kiện, vì với 40 cặp một mức tăng nhỏ khó đạt p thấp. smoke_required = 3 là giá trị cố định. |
| Có dùng ứng viên mẫu hoặc sửa tay không | _(điền)_ |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Cấu hình khóa, ứng viên và cụm dev | _(điền)_ |
| Dự đoán, bảng ghép cặp và thống kê | _(điền)_ |
| Token, quyết định và rollback | _(điền)_ |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | _(điền)_ |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | _(điền)_ |
| Δpass và Δtoken: dự đoán so với đo thật | _(điền)_ |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | _(điền)_ |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | _(điền)_ |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | _(điền)_ |
| Bước tiếp theo và cách kiểm chứng | _(điền)_ |
