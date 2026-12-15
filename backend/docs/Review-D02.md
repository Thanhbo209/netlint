# Netlint · Báo cáo rà soát ngày 1 và ngày 2

**15/12/2026 · Nhánh `dev` · Bản gốc `ca2291b` · Phạm vi 13–14/12 theo [lộ trình](../../README.md#roadmap)**

<!-- # Dev D01: nhóm đã xác nhận sáu tệp S1. Theo dõi biên nhận đăng ký riêng ở mục 5. -->
**Kết luận kỹ thuật** — Đã sửa lỗi lặp ID trong `selected` nêu ở Review-D01, kiểm tra lại sáu tệp S1, chạy **113/113 test đạt** và dựng lại lab ngoại tuyến thành công **2/2 vòng trên bản cuối**. Nhóm đã thống nhất sáu tệp của hợp đồng v1. Phần kỹ thuật D01–D02 và N01–N02 đã đạt.

## 1. Đối chiếu với roadmap

| Mốc | Kết quả đã xác minh | Trạng thái |
| --- | --- | --- |
| D01 · Hợp đồng v1 và đăng ký | Năm YAML và một JSON khớp dữ liệu N01. Trình đọc từ chối khóa trùng, ID lặp, sai phiên bản và sai danh sách test. | Đạt phần mã. Chưa thấy biên nhận Bảng A trong hồ sơ đã kiểm tra. |
| N01 · Luồng mạng và VM | Mẫu S1 có 6 node, 5 subnet, 10 IP, 3 luồng ALLOW và 3 DENY. Hồ sơ N01 ghi VM 2 vCPU, 4.096 MB RAM, MemAvailable 1,70 GiB, ổ gốc còn 28,7 GB và Docker hello-world đã chạy. | Dữ liệu khớp. Số liệu VM gốc lấy từ ghi chú ngày 13/12. Nhóm đã thống nhất bộ mẫu S1. |
| D02 · Parser, diff và mô tả | Đã kiểm tra tham chiếu, kiểu port và IP, add/remove/update, đổi thứ tự, đổi ID, xóa tài nguyên. [Bản mô tả](Netlint_Project_Description.md) có phạm vi và cách đo. | Đạt kỹ thuật. |
| N02 · Compose | Mỗi vòng có 5/5 bridge nội bộ, 6/6 container, 10/10 IP trong namespace, 2/2 HTTP, PostgreSQL nhận kết nối, không công bố cổng ra host. [Nhật ký chạy](Review-N02.txt) có SHA-256. | Đạt trên VMware tạm với cache Linux amd64. |

**Giới hạn kết luận.** S1 vẫn có `gate = PENDING` và `exit_code = null`. Chưa chạy T1–T6 liên vùng. Đồ thị ảnh hưởng, định tuyến, chính sách firewall, runner TCP và quyết định triển khai thuộc các mốc kế tiếp. Không dùng kết quả pytest hay N02 để kết luận rằng S1 đã bị chặn khi chạy thật.

## 2. Giải trình thay đổi cho Dev

Tìm `# Dev D01`, `# Dev N01`, `# Dev D02` và `# Dev N02` ngay cạnh phần sửa. Tất cả 18 tệp mã, cấu hình, danh sách image và test có thay đổi đều có ghi chú. Giữ nguyên sáu mẫu S1, `uv.lock` và HTML roadmap.

| Tệp | Vấn đề và cách sửa | Ảnh hưởng cần biết |
| --- | --- | --- |
| [json_reader.py](../app/parsers/json_reader.py) và [result.py](../app/schemas/result.py) | Trước đây thêm T1 lần hai vào `selected` vẫn được nhận. Nay kiểm tra riêng từng danh sách, trường bắt buộc, phiên bản, revision, mã thoát, kết quả từng test và kỳ vọng theo policy. | T1 được xuất hiện một lần ở mỗi danh sách. Thiếu cùng một ID ở cả hai vẫn bị phát hiện. Test không chọn phải có dòng SKIPPED. Từ chối PASS khi còn PENDING. Hàm đọc vẫn trả dict và cần bộ YAML đi kèm để đối chiếu. |
| [paths.py](../app/parsers/paths.py) và [yaml_loader.py](../app/parsers/yaml_loader.py) | Hai trình đọc dùng chung kiểm tra đường dẫn. Xác minh cả đích của từng tệp. Báo tên YAML thiếu hoặc dư trước khi phân tích. | Đặt bản sao YAML thử nghiệm ngoài thư mục S1. Mỗi kịch bản v1 có đúng 5 YAML. |
| [contract.py](../app/schemas/contract.py) | Thêm kiểm tra trùng ID ở danh sách, bộ test rỗng, node không interface, route không đích, subnet chồng lấn và IP dành riêng. Chặn việc tự ép số nguyên thành IP. | Theo mô hình lab, bridge giữ IP đầu của subnet. Next hop phải là IP của node khác nối trực tiếp. Attachment phải ứng với interface có trong topology. Vẫn cho phép xóa tài nguyên ở candidate hoặc ngắt A1 để ghi nhận diff. |
| [diff.py](../app/engines/diff.py) | Trước đây đảo danh sách đích R1 sinh update giả. Nay xét các đích như một tập sau khi đã kiểm tra trùng. | Chỉ bỏ qua thứ tự đích của tuyến. Đổi chiều TCP vẫn là thay đổi. Giữ thứ tự gốc trong before và after khi có thay đổi thật. |
| [pyproject.toml](../pyproject.toml), [app/__init__.py](../app/__init__.py) và [diff.py](../app/engines/diff.py) | Lệnh `backend` chỉ in lời chào. Đã trỏ lệnh vào cùng hàm demo S1 với `python -m app.engines.diff`. | Chạy `uv sync --locked` để cập nhật lệnh trong môi trường cũ. Lệnh chỉ in diff. CLI validate sẽ được tích hợp ở D04. |
| [main.py](../app/main.py) và [test_health.py](../tests/integration/test_health.py) | Trước đây test gọi trực tiếp hàm xử lý. Nay gọi `GET /v1/health` bằng TestClient qua ASGI, kiểm tra HTTP 200 và JSON. | Giữ nguyên hành vi endpoint. Trạng thái này chỉ xác nhận API trả lời. |
| [compose.yaml](../../lab/compose.yaml) và [images.txt](../../lab/images.txt) | Tag có thể thay đổi và Compose trước đây chỉ có healthcheck cho DB. Ghim hai digest đúng cache, thêm kiểm tra nội dung Web/API và dừng nếu tạo tệp health lỗi. | Script đọc images.txt cần bỏ dòng bắt đầu bằng `#`. Đặt forwarding của r1 và fw về 0 cho N02. N03 cần bật có chủ đích cùng chính sách mạng. |
| [verify.py](../../lab/verify.py) và [test_lab.py](../tests/integration/test_lab.py) | Bổ sung so sánh tĩnh Compose với S1 trong pytest và kiểm tra trực tiếp trên lab đã khởi động. | Script đọc IPAM, ánh xạ cổng, IP trong từng container và kiểm tra dịch vụ. Không tự chạy up hay down. Cần Python 3, PyYAML và Docker Compose để kiểm tra trực tiếp. |
| [test_contract_v1.py](../tests/integration/test_contract_v1.py), [test_cross_file_validation.py](../tests/unit/test_cross_file_validation.py), [test_topology.py](../tests/unit/test_topology.py) và [test_diff.py](../tests/unit/test_diff.py) | Bổ sung ca tái hiện từng lỗi, ca kiểm tra dữ liệu hợp lệ và ca giữ nguyên chiều TCP. | Các thử nghiệm sai dữ liệu dùng bản sao tạm hoặc đối tượng trong bộ nhớ. |
| [README dự án](../../README.md), [README lab](../../lab/README.md) và [mô tả dự án](Netlint_Project_Description.md) | Cập nhật cách chạy, giới hạn nghiệm thu và đường dẫn bằng chứng. | Phân biệt 67 ca ở bản gốc với kết quả rà soát hiện tại. |

## 3. Bằng chứng kiểm thử

| Lần kiểm tra | Kết quả |
| --- | --- |
| Bản gốc trên Python 3.13.18, thư viện theo `uv.lock` | 67 đạt. |
| Thêm 34 ca đầu tiên, trước khi sửa mã | 69 đạt, 32 không đạt. Đây là số ca tái hiện, nhiều ca cùng kiểm tra một lỗi. |
| Bản cuối sau khi sửa và bổ sung thêm ca kiểm thử | **113 đạt, 0 lỗi**, gồm 78 unit và 35 tích hợp. Tăng 46 ca so với bản gốc. |
| Ruff và Git | `ruff check`, `ruff format --check` và `git diff --check` đều đạt. |
| Đối chiếu độc lập | Công cụ `doi_chieu.py` của N01 xác nhận 6/6 tệp khớp về dữ liệu. Loader của dự án từ chối mẫu lặp F3 ở dòng 14. Năm YAML và kỳ vọng T1–T6 khớp roadmap. |
| So sánh hai lệnh demo | Cùng trả đúng một thay đổi. Tệp JSON mẫu giữ nguyên. |

```json
[{"id":"F3","op":"remove","before":["api","db","tcp",5432],"after":null}]
```

**Nguồn bằng chứng mạng.** Log N02 cũ gắn với commit `948e982` có Compose khác bản `dev`. Lần rà soát này chỉ lấy bộ image đã xác minh từ gói lưu cũ. Máy ảo tạm dùng Ubuntu 26.04.1 LTS, Docker 29.10.2, Compose 5.8.1, 2 vCPU, RAM 4 GB, không có card mạng. Ubuntu báo hết thời gian chờ mạng khi khởi động. Sau đó hai vòng chạy bằng cache đều hoàn tất với `--pull never`. Đã đối chiếu SHA-256 của Compose, danh sách image, script và topology với tệp trong VM sau khi chuẩn hóa xuống dòng LF.

**VM Netlint chính** có tên hiển thị NetLab. Không khởi động, gỡ container hay đổi cấu hình VM này. Việc dựng lại lab diễn ra trên VM tạm vì dữ liệu PostgreSQL trong tmpfs mất khi dừng. VM tạm đã tự tắt và thư mục đĩa thử đã được dọn.

## 4. Cách kiểm tra lại

Từ thư mục `backend/` trong bản checkout của dự án, dùng các lệnh sau.

```bash
# Dev D02: đồng bộ theo lockfile trước khi gọi lệnh backend đã cập nhật.
uv sync --locked
uv run python -m pytest -q
uv run ruff check app tests ../lab
uv run ruff format --check app tests ../lab
uv run python -m app.engines.diff
uv run backend
```

Trong thư mục `lab/` của VM thử có sẵn image và PyYAML, dùng các lệnh sau. Nếu lab đã chạy và cần giữ nguyên dữ liệu, chỉ dùng `python3 verify.py`.

```bash
# Dev N02: chỉ dựng bằng cache trên VM thử đã kiểm tra dải mạng.
docker compose config -q
docker compose up -d --pull never --wait
python3 verify.py
```

## 5. Bàn giao và đăng ký

<!-- # Dev D02: giữ quy ước CLI để tích hợp ở mốc sau, bỏ yêu cầu duyệt lại sáu tệp. -->
1. **Dev và Network** dùng chung sáu tệp S1 đã thống nhất. Khi tích hợp CLI, mã 0 là PASS, 1 là FAIL, 2 là ERROR. Chỉ mã 0 mới cho phép triển khai mô phỏng. Mã của runner có quy ước riêng trong roadmap.
2. **Trưởng nhóm** đối chiếu biên nhận đăng ký Bảng A, Nhóm 2 và quyền vào cổng. Chưa thấy bằng chứng trong tài liệu đã kiểm tra. Nếu chưa có xác nhận, ghi lại trở ngại và liên hệ BTC theo roadmap. Không có thao tác đăng ký, gửi thư hoặc nộp hồ sơ trong lần rà soát này.

<!-- # Dev D02: giữ mốc đối chiếu cố định khi đưa báo cáo vào Git. -->
Mã `ca2291b` là bản dùng để đối chiếu ban đầu trên nhánh `dev`. Kế hoạch sáu ngày từ 15–20/12/2026 dành cho các công việc tiếp theo trước hạn nộp 21/12/2026.
