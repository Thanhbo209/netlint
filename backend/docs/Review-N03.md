# Netlint · Bàn giao Network ngày 15/12/2026

<!-- # Dev N03: kết quả xác nhận từ Terminal do người chạy cung cấp, giữ log VM thử riêng. -->
**N03 ĐẠT trên NetLab chính.** Sau bản vá N03FIX, baseline đạt 6/6, chỉ T3 bị chặn khi xóa F3 và cả sáu luồng trở lại đúng chính sách sau reset.

<!-- # Dev N03: ghi riêng môi trường kiểm thử để không gán kết quả của n03test cho NetLab. -->
**Phạm vi** — N03 và phần TCP runner, reset của N04 được xếp vào ngày đầu lịch sáu ngày. Bản GitHub được đối chiếu là `dev@9429e06`. Sáu tệp hợp đồng S1 và cấu hình Compose N02 được giữ nguyên.

## Nghiệm thu bằng TCP thật

[Nhật ký VMware](Review-N03.txt) ghi từ máy thử `n03test` không có NIC ngoài, 2 vCPU, RAM 4 GiB. Lượt chạy dùng Docker Compose và hai image từ cache N02 đã kiểm SHA-256. Thời gian đo là thời gian chờ thực tế của socket, có thể nhỉnh hơn cấu hình 1.500 ms do lập lịch.

| ID | Luồng TCP | Baseline b1 | Xóa F3 ở c1 | Reset về b1 |
| --- | --- | --- | --- | --- |
| T1 | Client → Web 80 | ALLOW | ALLOW | ALLOW |
| T2 | Web → API 8000 | ALLOW | ALLOW | ALLOW |
| T3 | API → DB 5432 | ALLOW | **DENY · FAIL** | ALLOW |
| T4 | Web → DB 5432 | DENY | DENY | DENY |
| T5 | Client → DB 5432 | DENY | DENY | DENY |
| T6 | Client → API 8000 | DENY | DENY | DENY |

- CLI Network trả 0 với b1 và 1 với c1. T3 là vi phạm duy nhất. PostgreSQL trả lời `pg_isready` cả trước và sau timeout. Bộ đếm drop đúng luồng ở fw tăng. Ba luồng cấm vẫn bị chặn.
- Trường hợp thiếu runner trả 2. Một ca riêng chủ động gây ngoại lệ sau khi nạp c1. Runner nạp lại b1 trong `finally`, xác nhận 6/6 rồi đo lại T3 thành công. Ca này mô phỏng ngoại lệ trong chương trình, chưa kiểm chứng mất điện hoặc SIGKILL.
- Đã so sánh giá trị ip_forward, danh sách bảng nft và các tuyến IPv4 trên hệ điều hành bao quanh container trước và sau kiểm thử. Ba kết quả giữ nguyên. Các tuyến, luật và cờ chuyển tiếp có hiệu lực trong namespace của container. Chạy lại sau khi Docker tạo lại container.
- 141 ca pytest đã đạt, trong đó có 28 ca mới. Ruff check và format đạt. Các ca pytest dùng mô phỏng để tái hiện lỗi. Bằng chứng mạng thật nằm trong nhật ký VMware.

## Giải trình theo tệp

| Thay đổi | Mục đích |
| --- | --- |
| [init_net.py](../../lab/init_net.py) | Kiểm SHA-256 năm YAML, khóa lượt chạy, kiểm namespace và địa chỉ. Dùng `nsenter` với fd đã xác nhận. Tạo 16 tuyến hai chiều, nạp bảng riêng trong fw và bật forwarding trên r1, fw. Sinh luật từ YAML để tránh bản sao F1–F3 lệch cấu hình. |
| [runner.py](../../lab/runner.py) | Nhận manifest v1, đo TCP từ đúng IP, so listener và bộ đếm, xuất JSON riêng với log, kiểm reset. CLI gọi runner có tối đa 90 giây, trong đó runner giới hạn 66 giây cho lượt chính và tối đa 20 giây cho khôi phục. |
| [check_s1.py](../../lab/check_s1.py) | Gọi runner qua argv. Kiểm ID, revision, run_id, địa chỉ, cổng và bằng chứng trước khi trả mã 0/1/2. Đây là CLI kiểm tra Network. Dev còn cần ghép lệnh validate, đồ thị ảnh hưởng và quyết định triển khai. |
| [run_n03.sh](../../lab/run_n03.sh) | Kiểm cache, chạy Compose với `--no-recreate`, ghi log riêng và kiểm hai revision. Không gọi down. Phiên chạy bằng ISO có thêm bước kiểm tra gói và đồng bộ Git ngoại tuyến của người dùng. |
| [test_network_runner.py](../tests/integration/test_network_runner.py) | Kiểm tuple, diff luật, ID lặp, sai SHA, listener chết, timeout thiếu chứng cứ, sai địa chỉ và lỗi reset. |
| [README lab](../../lab/README.md) và [quy tắc bỏ qua](../../lab/.gitignore) | Hướng dẫn chạy lại, loại cache và log cục bộ khỏi Git. |

## Gói Ubuntu

<!-- # Dev N03: tách lần lỗi trên NetLab chính khỏi phép đo thành công trong VM thử. -->
**Cập nhật tương thích với N02.** Lần chạy đầu trên NetLab chính dừng ở Web với `b1 exit=2` và lỗi `'Health'`. Docker giữ lại container cũ. [verify.py](../../lab/verify.py) trước đó đọc trực tiếp trường tùy chọn `State.Health`. Bản sửa vẫn kiểm nội dung Web, API và trạng thái PostgreSQL khi thiếu trường này. Nếu có trường, Docker phải báo `healthy`. Chín ca hồi quy bổ sung đưa tổng số lên **150 ca pytest đạt**. Nhật ký VM thử phía trên được tạo trước bản sửa này.

Đĩa dữ liệu `NETLINT` chứa hai nhánh đã kiểm tra từ GitHub (`dev@9429e06`, `main@6f133a8`), tệp S1 và mã mới. Script phụ `sync.sh` chỉ cập nhật nhanh trên đúng nhánh khi nhận diện được một repo sạch. Hai roadmap HTML được sao lưu trước khi cập nhật. Nếu checkout đang sửa, script giữ nguyên và tạo bản riêng. Đã thử cả hai trường hợp trên VM thử. Các tệp N03 mới chưa đưa vào staging, commit hay push.

## Xác nhận trên VM NetLab chính

<!-- # Dev N03: ghi đúng thư mục thực thi để nhóm không nhầm với checkout gốc. -->
Theo đầu ra Terminal do thành viên Network cung cấp, máy `netlint-lab` chạy Docker 29.10.2 và Compose 5.8.1, có đủ 6/6 container. Lệnh `bash /run/media/netlint/N03FIX/retry.sh` cho kết quả sau.

```text
b1 exit=0
c1 exit=1
b1 T1=ALLOW T2=ALLOW T3=ALLOW T4=DENY T5=DENY T6=DENY
c1 T1=ALLOW T2=ALLOW T3=DENY T4=DENY T5=DENY T6=DENY
N03 PASS | baseline 6/6 | S1 only T3 failed | reset 6/6
```

Mã 1 đúng với kịch bản S1 vì T3 từ API đến PostgreSQL qua TCP 5432 chuyển từ ALLOW sang DENY khi bỏ F3. Năm luồng khác giữ nguyên. Lượt này xác nhận phần Network. Việc tích hợp với CLI `validate` của Dev được theo dõi riêng.

- Log trên Ubuntu nằm tại `/home/netlint/Netlint-N03.N6kH04/lab/runs/n03.jL8gFV/`. Tệp `Review-N03.txt` vẫn là nhật ký của VM thử.
- Lần đầu báo `SYNC SKIP`, giữ nguyên repo gốc `~/netlint` và tạo bản sao `~/Netlint-N03.N6kH04/netlint` tại `dev@9429e06`. Lệnh chạy lại dùng `~/Netlint-N03.N6kH04/lab`. Kết quả này không xác nhận repo gốc đã cập nhật.
