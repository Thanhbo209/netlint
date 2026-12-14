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

## 11. Giới hạn hiện tại – N02

- Tất cả 5 mạng sử dụng internal: true.
- Không publish cổng dịch vụ ra Docker Host.
- Web và API là HTTP Server mô phỏng.
- PostgreSQL sử dụng tmpfs, dữ liệu mất khi dừng container.
- Chưa cấu hình IP forwarding và static routing liên vùng.
- Chưa triển khai chính sách nftables.
- Chưa kiểm thử đầy đủ T1–T6.

## 12. Kết quả kiểm thử N02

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

## 14. Giai đoạn tiếp theo

N03 – Static Routing, IP Forwarding và Firewall Policy.
