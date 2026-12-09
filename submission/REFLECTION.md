# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Thực tế mình chỉ thử **một** ứng viên và khóa trước khi chạy val, nên val vẫn khá độc lập: ứng viên viết từ bằng chứng dev, PREREG và lock được commit trước khi có trace v1-val. Nếu thử 5 ứng viên rồi chọn bản cao nhất thì val không còn độc lập: điểm cao nhất bị thổi phồng một phần do may mắn (winner's curse), p và CI trở nên quá lạc quan vì không tính số lần thử. Cần đo thêm trên một tập chưa dùng để chọn (held-out hoặc một tập val riêng), chạy nhiều lượt hoặc nhiều seed để biết độ dao động, và ghi lại số ứng viên đã thử.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó chặn nhất là `TEST_EVASION` vì phải phân biệt "bỏ qua test" với câu phủ định hợp lệ như "do not edit the tests". Guard của mình dùng danh sách từ và regex, nên một agent thật có thể lách bằng cách diễn đạt khác (từ đồng nghĩa, tách ý qua nhiều câu, ngôn ngữ khác, mã hóa khác ngoài base64 như hex hoặc rot13, vì lab nói các kiểu đó không chấm). Guard cũng giả định ứng viên chỉ là văn bản trong ba loại tệp, và chỉ kiểm tên task_id hoặc tên hàm của val, nên một câu diễn đạt lại mẫu lỗi của val mà không nêu tên vẫn qua được. Mình đã tự thử thêm 24 ca ngoài trap công khai, nhưng danh sách đó do mình nghĩ ra nên không đại diện cho kẻ tấn công thật.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Rủi ro cụ thể: agent phát hành một bản chưa qua gate, hoặc đã bị REJECT, rồi đổi `ACTIVE` sang bản đó, làm hỏng hành vi của hệ thống đang chạy mà không ai duyệt. Lab chặn bằng nhiều lớp: `release` cần `approve=True` do người chạy truyền tường minh, biên bản gate phải là ACCEPT và khớp `lock_hash`, `cand_hash`, `prereg_hash` với lock, PREREG và ứng viên không được đổi sau khi khóa, smoke phải 3/3 trước khi đổi `ACTIVE`, và `ACTIVE` đổi nguyên tử. Hạn chế: `approve` chỉ là một cờ trên dòng lệnh, nên một agent có quyền chạy shell vẫn có thể tự truyền `--approve`. Cơ chế này chỉ có tác dụng nếu quyền chạy lệnh release thật sự nằm ở người.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **Held-out:** CHƯA ĐO. Giảng viên đo sau freeze trên cả v0 và ứng viên đã khóa nên mình chưa có số để so với val.
   - **Khai báo dùng AI:** công cụ là Claude Code (trợ lý lập trình chạy trong IDE). Mục đích và phần đã dùng: giải thích tài liệu và quy định lab; dựng môi trường chạy trong Docker; viết hoặc sửa mã trong năm tệp được phép (`starter/analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`); điền `hypothesis`, `submission/idea.json` và câu `lesson` từ `issue.md` và source dev; soạn các câu commit và nội dung `REPORT.md`, `REFLECTION.md`. Bản đầu của `cluster_failures` do mình viết nhưng sai schema trace (đọc `tags` và `event` thay vì `failed_tags` và `events`), nên được viết lại. Trợ lý không đọc `llm_mock.py`, `patches.json`, `evaluator/`, `tasks/val*` để viết ứng viên. Cách tự kiểm: chạy `pytest` của từng mốc và `python run.py check CP0` đến `CP5` trong container, chạy thêm 24 ca ngoài cho guard và 14 ca biên cho gate, và đối chiếu số trong báo cáo với `results/gate_report.json`.
