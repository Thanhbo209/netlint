# Netlint – Docker Network Lab

## 1. Mục đích

Môi trường mạng doanh nghiệp mô phỏng phục vụ kiểm chứng
các thay đổi cấu hình mạng của Netlint.

Lab được triển khai bằng Docker Compose trên Ubuntu,
gồm 6 container và 5 mạng Bridge nội bộ.

## 2. Môi trường đã kiểm thử

- Ubuntu 26.04.1 LTS
- Docker Engine 29.10.2
- Docker Compose v5.8.1
- VMware Workstation
- RAM VM 4 GB
- 2 vCPU

## 3. Sơ đồ mạng

```text
                 CLIENT
                10.42.0.10
                    |
                  EDGE
                    |
                10.42.0.2
                   R1
                10.42.1.2
                    |
                 TRANSIT
                    |
                10.42.1.3
                   FW
              /     |     \
            DMZ    APP    DATA
             |      |       |
            WEB    API      DB
            :80   :8000   :5432
```

## 4. Network Addressing

| Network | Subnet | Docker Gateway |
|---------|--------|----------------|
| edge | 10.42.0.0/24 | 10.42.0.1 |
| transit | 10.42.1.0/24 | 10.42.1.1 |
| dmz | 10.42.10.0/24 | 10.42.10.1 |
| app | 10.42.20.0/24 | 10.42.20.1 |
| data | 10.42.30.0/24 | 10.42.30.1 |

## 5. Container Inventory

| Container | Network | IPv4 | Service |
|-----------|---------|------|---------|
| client | edge | 10.42.0.10 | Test Client |
| r1 | edge | 10.42.0.2 | Router |
| r1 | transit | 10.42.1.2 | Router |
| fw | transit | 10.42.1.3 | Firewall |
| fw | dmz | 10.42.10.2 | Firewall |
| fw | app | 10.42.20.2 | Firewall |
| fw | data | 10.42.30.2 | Firewall |
| web | dmz | 10.42.10.10 | HTTP 80 |
| api | app | 10.42.20.10 | HTTP 8000 |
| db | data | 10.42.30.10 | PostgreSQL 5432 |

## 6. Docker Images

- busybox:1.37.0-musl
- postgres:17-alpine

[images.txt](images.txt) và [compose.yaml](compose.yaml) ghim cùng hai digest SHA-256. Khi đọc danh sách bằng script, bỏ qua dòng bắt đầu bằng `#`. Bản kiểm tra ngoại tuyến dùng gói Linux amd64.

## 7. Khởi động lần đầu

Thực hiện từ thư mục gốc repository.

```bash
cd lab
docker compose config -q
docker compose pull
docker compose up -d --wait
```

## 8. Khởi động Offline

Yêu cầu các Docker image đã được tải trước.

```bash
docker compose up -d --pull never --wait
```

## 9. Kiểm tra hệ thống

Từ thư mục `lab/`, dùng Python 3 có PyYAML để kiểm tra lab đã khởi động. Lệnh này chỉ đọc trạng thái. Nó đối chiếu IPAM, tên mạng, IP trong từng namespace, cổng công bố và ba dịch vụ với cấu hình S1.

```bash
# Dev N02: chạy sau khi up --wait thành công, giữ nguyên lab đang chạy.
python3 verify.py
```

`N02 PASS` xác nhận cấu hình mạng nội bộ và dịch vụ sẵn sàng. Các phép thử T1–T6 cần cấu hình liên vùng ở mốc sau.

### Container

```bash
docker compose ps
```

### Network

```bash
docker network ls
```

### Web Server

```bash
docker compose exec fw wget -qO- http://10.42.10.10/health
```

Expected output: web

### API Server

```bash
docker compose exec fw wget -qO- http://10.42.20.10:8000/health
```

Expected output: api

### PostgreSQL

```bash
docker compose exec db pg_isready -h 10.42.30.10 -p 5432 -U postgres
```

Expected output: accepting connections

## 10. Dừng và khôi phục Lab

```bash
docker compose down
docker compose up -d --pull never --wait
```

<!-- # Dev N03: mô tả trạng thái ngay sau Compose, trước khi chạy init_net.py. -->
## 11. Giới hạn của Compose ở N02

- Tất cả 5 mạng sử dụng internal: true.
- Không publish cổng dịch vụ ra Docker Host.
- Web và API là HTTP Server mô phỏng.
- PostgreSQL sử dụng tmpfs, dữ liệu mất khi dừng container.
- Chưa cấu hình IP forwarding và static routing liên vùng.
- Chưa triển khai chính sách nftables.
- Chưa kiểm thử đầy đủ T1–T6.

## 12. Kết quả kiểm thử N02

[Nhật ký 15/12/2026](../backend/docs/Review-N02.txt) ghi hai vòng dựng và gỡ thành công trên VM VMware tạm, 2 vCPU, RAM 4 GB, không gắn card mạng. Mỗi vòng dùng `--pull never --wait`. VM Netlint chính được giữ nguyên.

| Hạng mục | Kết quả |
|----------|---------|
| Internal Networks | PASS – 5/5 |
| Containers | PASS – 6/6 |
| Static IPv4 | PASS – 10/10 |
| HTTP Services | PASS – 2/2 |
| PostgreSQL Readiness | PASS |
| No Published DB Port | PASS |
| Offline Deployment | PASS |
| IP Persistence After Recreation | PASS |

## 13. Tài liệu tham chiếu

- [Topology](../backend/contracts/v1/examples/S1/topology.yaml)
- [Baseline](../backend/contracts/v1/examples/S1/baseline.yaml)
- [Candidate](../backend/contracts/v1/examples/S1/candidate.yaml)
- [Policies](../backend/contracts/v1/examples/S1/policies.yaml)
- [Test Cases](../backend/contracts/v1/examples/S1/test-cases.yaml)

<!-- # Dev N03: tách kết quả N02 khi vừa up khỏi bước thiết lập và đo mạng liên vùng. -->
## 14. N03 và runner S1

Trong Ubuntu của lab, cần Docker Compose v2 trở lên, Python 3 với PyYAML, iproute2, nftables, nsenter, sysctl và sudo. Dùng đúng project Compose `netlint-lab` của nhóm và Docker cục bộ. Các subnet 10.42.x.0/24 phải dành riêng cho lab. Chỉ chạy trên VM thử nghiệm của nhóm.

Từ thư mục `lab/` đã có hai image theo digest trong cache, chạy một lệnh sau.

```bash
# Dev N03: giữ container đang có, kiểm tra b1, c1 rồi xác nhận reset.
bash run_n03.sh
```

Lệnh lưu JSON và log theo từng lần trong `lab/runs/`. Khi dùng đĩa ngoại tuyến `NETLINT`, chạy bằng tài khoản Ubuntu bình thường. Script kiểm SHA-256, giải nén vào thư mục mới trong Home và dùng image trong đĩa khi cache còn thiếu. Nếu đĩa có gói Git, script đồng bộ đúng nhánh dev hoặc main bằng fast-forward khi có đúng một bản dự án sạch được nhận diện. Xem `sync.log` tại thư mục vừa tạo. Bản có thay đổi cục bộ được giữ nguyên. Mã N03 vẫn chưa commit.

```bash
# Dev N03: Ubuntu 26.04 trên NetLab gắn DVD dưới /run/media. Hỗ trợ cả /media.
disc="/run/media/$USER/NETLINT"
if [ ! -f "$disc/run.sh" ]; then disc="/media/$USER/NETLINT"; fi
bash "$disc/run.sh"
```

### Chạy từng bước

<!-- # Dev N03: tránh phá container và dữ liệu DB khi nâng từ Compose N02 cũ. -->
Nếu Docker giữ container N02 cũ bằng `--no-recreate`, Web và API có thể thiếu `State.Health`. Khi đó `verify.py` kiểm tra trực tiếp nội dung HTTP của từng dịch vụ và chạy `pg_isready` cho DB. Nếu Docker có trạng thái sức khỏe, trạng thái đó cũng phải là `healthy`. Không cần `docker compose down` để cập nhật trình kiểm tra.

```bash
# Dev N03: chỉ cần up khi chưa có đủ container. Không dùng down để reset S1.
sudo docker compose up -d --no-recreate --pull never --wait
sudo python3 verify.py
sudo python3 init_net.py
sudo python3 check_s1.py b1
sudo python3 check_s1.py c1
```

- `init_net.py` đối chiếu SHA-256 của năm YAML S1, khóa lượt chạy, kiểm namespace, nạp bảng `ip netlint_s1` trong fw, cài 16 tuyến cụ thể và bật chuyển tiếp IPv4 trên fw và r1. Gọi lại để đặt b1 sau khi container được tạo lại. Thao tác này không sửa bảng nft của host.
- `runner.py` kiểm đủ T1–T6 ở b1. Với c1, runner đổi chính sách trong fw, đo các ID được chọn, phục hồi b1 trong `finally` và kiểm lại sáu luồng. Từng phép thử bind địa chỉ nguồn, chờ tối đa 1.500 ms và so bộ đếm ở fw. Một timeout thiếu bằng chứng hoặc mất listener trả lỗi hạ tầng. Lệnh chạy lại b1 là cách khôi phục sau mất điện hoặc SIGKILL.
- `check_s1.py` là lệnh kiểm tra riêng cho Network, không đưa ra quyết định triển khai của backend. Mã 0 cho baseline đạt, mã 1 khi phát hiện vi phạm chính sách, mã 2 khi kết quả không đáng tin. S1 đúng kịch bản nếu chỉ T3 thất bại rồi reset đạt 6/6. Lệnh `run_n03.sh` trả 0 khi chứng minh được toàn bộ chuỗi này.

### Giao tiếp với Dev

Truyền một đối số JSON bằng argv. Có thể bổ sung trường `sha256` là SHA-256 của YAML revision tương ứng sau chuẩn hóa LF.

```bash
# Dev N04: ví dụ hợp đồng v1 cho S1. Dùng run_id riêng cho từng lần tích hợp.
sudo python3 runner.py '{"version":"1.0","fixture":"S1","revision":"c1","run_id":"n03-example","selected":["T1","T2","T3","T4","T5","T6"],"timeout_ms":1500}'
```

Runner chỉ ghi một object JSON ra stdout và log ra stderr. Object thành công có `version`, `run_id`, `revision`, `results` theo thứ tự selected. Runner trả 0 khi phép đo hợp lệ kể cả T3 FAIL. Lỗi manifest, lỗi môi trường hoặc không xác minh được reset trả 2. CLI Dev cần đặt giới hạn 90 giây, kiểm kết quả trước khi ghép diff, impact, static checks và gate.

[Xem kết quả N03 và giải trình](../backend/docs/Review-N03.md) · [Nhật ký thử nghiệm](../backend/docs/Review-N03.txt)
