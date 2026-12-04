# Báo cáo công bố orders

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên dữ liệu tích hợp (`results/quality.json`, `results/integration.json`), số đơn vị lỗi và action của 6 chiều lần lượt là: Q01 accuracy có `32/4054` (`HOLD`), Q02 consistency có `8/2000` (`HOLD`), Q03 completeness có `9/4252` (`QUARANTINE`), Q04 validity có `27/4252` (`QUARANTINE`), Q05 uniqueness có `162/4090` (`WARN`) và Q06 timeliness có `60/4252` (`PASS`, vì tỷ lệ đạt `0.9859 >= 0.95`). Hai rule dùng `WARN` là Q05 và Q06; nếu đổi Q05 hoặc Q06 sang `HOLD`, `decide_action` sẽ chặn toàn bộ lô (`HOLD`) ngay cả khi replay trùng khóa có thể khử ở Silver hoặc biên bản ghi trễ vẫn nằm trong ngưỡng chấp nhận. Gold đối soát theo nhóm `(cutoff_utc, order_date_utc, region, currency)` để phát hiện thiếu, dư nhóm hoặc lệch tổng hợp giữa Silver và bảng ứng viên, kết hợp đối chiếu mức đơn hàng để chỉ ra nguyên nhân cụ thể. Trong `results/gate.json` (`hold.order_diffs`), đơn `O-1042` ở Silver có `silver_vnd = 240000` nhưng ứng viên lỗi ghi `candidate_vnd = 480000` (đếm lặp replay), khiến cổng Gold trả `HOLD` với `reason = GROUP_MISMATCH` và giữ nguyên con trỏ `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Trong `results/quarantine.jsonl`, bản ghi `orders:2:369` (`raw_ref = order_events.jsonl#L370`, `rule_id = Q01`, `code = ACCURACY_MISMATCH`) ứng với đơn `O-01136` (`source_seq = 2`). Ở `data/integration/order_events.jsonl` dòng 370, sự kiện có `amount_vnd = 256500` (số nguyên không âm) và `status = "paid"` hợp lệ nên vượt qua Q04 validity, nhưng `data/integration/payments_ledger.csv` lại ghi `amount_vnd = 256000` cho `(O-01136, 2)`. Điều này cho thấy validity chỉ kiểm tra kiểu dữ liệu, miền giá trị và cấu trúc cục bộ của từng bản ghi, không thể phát hiện sai lệch ngữ nghĩa hay gian lận/nhầm lẫn số tiền so với thực tế giao dịch. Trong hệ thống thật, cần đối chiếu chéo với các nguồn đối chứng độc lập (source of truth) như sổ cái thanh toán (`payments_ledger`), sao kê cổng thanh toán/ngân hàng và snapshot trạng thái chuẩn từ hệ thống vận hành.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

Theo `results/ci/results.xml` và `results/ci/summary.json`, ma trận CI cho ba kết luận: `minor_rename` bị `BLOCK` (`BREAKING_REQUIRES_MAJOR`, `fixture_check = SKIPPED`) do đổi `status` thành `order_status` tạo 2 thay đổi `BREAKING` (`REMOVE` và `ADD`) nhưng chỉ tăng minor; `major_unapproved` bị `BLOCK` (`MISSING_CONSUMER_APPROVAL`, `SKIPPED`) vì thiếu phê duyệt của các consumer bắt buộc gắn với digest candidate; `major_approved` đạt `PASS` (`MIGRATION_VERIFIED`, `PASS`) nhờ tăng lên major (`2.0.0`), đủ phê duyệt và qua `fixture_valid`. Khi đổi `status` sang `order_status` trên thực tế, nên phát hành phiên bản major `2.0.0`, giữ song song cả hai cột theo chu kỳ tương thích (ví dụ 14–30 ngày qua bước expand–migrate–contract) để các consumer chuyển đổi dần, và chỉ cho phép merge khi đủ người duyệt bắt buộc trong `contracts/ownership.yaml` (`revenue_dashboard`, `cancel_training_set`, `orders_agent`). Một dòng RACI trích từ `contracts/ownership.yaml` với đúng một `A`: `orders_owner: A`, `orders_steward: R`, `platform_custodian: R`, `privacy_officer: C`, các consumer bắt buộc (`revenue_dashboard`, `cancel_training_set`, `orders_agent`): `C`.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Trong `results/lineage/deck/events.jsonl`, job `normalize_orders` có run ID là `7924f02e-8cad-5692-bb04-7b3993fccb16` (được ghi vào `_ol_run_id` của Silver trong `results/gate.json`). Đường truyền cột từ nguồn tới view trong `results/lineage/deck/impact.json` đi qua 4 nút: `source.orders/status` → `bronze.order_events/after.status` → `silver.orders/status` → `serving.orders_agent/order_status`. Với `coverage = "2/3"` trong ca `deck`, đoạn từ `bronze.order_events/after.status` tới `serving.orders_agent/order_status` là `CONFIRMED_IMPACT`, còn đường từ `source.orders/status` tới view chỉ kết luận được là `POSSIBLE_IMPACT` vì thiếu cạnh đầu tiên từ nguồn vào Bronze. Ở `results/lineage/full/impact.json`, khi bổ sung đầy đủ sự kiện `START` và `COMPLETE` của job `ingest_orders` (tạo cạnh `source.orders/status` → `bronze.order_events/after.status`), độ phủ đạt `3/3` và toàn bộ đường dẫn tới `serving.orders_agent/order_status` được xác nhận thành `CONFIRMED_IMPACT`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Theo `results/audit.jsonl` và `results/access.json`, yêu cầu `req-01` (`agent_north`, `action = read`, `resource = orders_agent`, `region = NORTH`) được `ALLOW` (`ALLOW_REGION`), thực hiện 1 lượt SQL và trả 1 dòng (`O-1042`, `masked_email = n***@orders.invalid`, `delivery_note` đã che `[PHONE]`); trái lại, `req-03` (`agent_north` yêu cầu `region = SOUTH`) bị `DENY` (`REGION_DENIED`), trả `[]` với `sql_calls = 0`. Trên tập kiểm định công khai (`results/pii.json`), detector đạt `tp = 78`, `fp = 0`, `fn = 0` (`precision = 1.0`, `recall = 1.0`, `errors = []`); tuy nhiên, khi detector regex bỏ sót định danh không theo mẫu (như `full_name` hay `customer_id`), nhãn `classification` trong `contracts/customers.odcs.yaml` (`restricted` cho `full_name`, `email`, `phone`, `national_id`; `internal` cho `customer_id`, `segment`) kết hợp với view `serving.orders_agent` vẫn ngăn lộ cột thô ra ngoài projection. Căn cứ Luật 91/2025/QH15 (Điều 2 khoản 1, 11; Điều 3 khoản 2–4; Điều 14 khoản 1, 3) và Nghị định 356/2025/NĐ-CP (Điều 3 khoản 1, 7, 11; Điều 5 khoản 2–5; Điều 9 khoản 2 điểm b–c), các trường `full_name`, `email`, `phone`, `national_id` và `customer_id` (liên kết được tới cá nhân) đều cần bảo vệ; view hiện tại mới ẩn cột thô, lọc vùng và che email/span trên `delivery_note` nhưng vẫn cần chính sách lưu giữ rõ ràng. Do đó, đề xuất giữ dữ liệu `quarantine` tối đa 30 ngày để phục vụ đối soát, sửa lỗi và phát lại (phù hợp khung xử lý yêu cầu xóa 20–30 ngày tại Điều 5 Nghị định 356/2025/NĐ-CP), sau đó xóa/hủy an toàn khi hết mục đích xử lý theo Điều 14 Luật 91/2025/QH15.
