# Netlint – Kiểm chứng thay đổi hạ tầng mạng trước triển khai

**HUTECH IT Got Talent 2026 · Bảng A · Nhóm 2 – Mạng máy tính, Truyền thông**

## Tóm tắt ngắn

Một thay đổi tường lửa có thể khiến API mất kết nối với cơ sở dữ liệu dù cấu hình vẫn đúng cú pháp. Netlint giúp nhóm vận hành so sánh hai phiên bản cấu hình trước khi triển khai. Nhóm dự kiến dùng đồ thị phụ thuộc để xác định dịch vụ có nguy cơ gián đoạn và chọn phép thử TCP trong mạng Docker cô lập. Trên cùng năm kịch bản, nhóm sẽ so sánh việc chạy chọn lọc với chạy đủ sáu phép thử về số lỗi bỏ sót, số phép thử và tổng thời gian kiểm chứng.

## Mô tả ý tưởng

Trong một ứng dụng đặt hàng, máy chủ Web gọi API và API truy cập PostgreSQL. Nếu người quản trị vô tình xóa luật cho phép API kết nối tới cơ sở dữ liệu, trang Web vẫn có thể mở được nhưng người dùng có thể không đặt được hàng. Trước khi duyệt thay đổi, nhóm vận hành cần biết dịch vụ nào có nguy cơ gián đoạn và cần kiểm tra kết nối nào để xác nhận.

Netlint đọc bản cấu hình đã duyệt và bản đề xuất từ các tệp YAML quản lý bằng Git. Công cụ so sánh từng tuyến mạng, kết nối của máy vào mạng và luật tường lửa theo mã định danh. Khi một luật bị xóa, Netlint giữ lại nguồn, đích, giao thức và cổng của luật cũ. Nhờ đó, nhóm có thể lần theo quan hệ phụ thuộc ngay cả khi kết nối đã biến mất khỏi bản đề xuất.

Nhóm sẽ xây dựng đồ thị phụ thuộc từ cả hai phiên bản, đối chiếu toàn bộ cấu hình với chính sách đã duyệt và chạy các phép thử TCP trong mạng Docker cô lập. Báo cáo sẽ giải thích vì sao từng phép thử được chọn và phân biệt dịch vụ có nguy cơ bị ảnh hưởng với kết nối đã xác nhận có lỗi. Hệ thống chỉ cho phép bước triển khai mô phỏng tiếp tục khi các kiểm tra đạt yêu cầu và môi trường thử nghiệm đã được khôi phục.

Nhóm sẽ đánh giá liệu việc chọn phép thử theo phạm vi ảnh hưởng có giảm thời gian kiểm chứng mà vẫn phát hiện được các lỗi đã cài trước hay không. Với mỗi thay đổi, nhóm sẽ so sánh hai chế độ trên cùng cấu hình, ghi lại cả những lần chạy chọn lọc chậm hơn hoặc bỏ sót lỗi.

## Phạm vi và kế hoạch đánh giá

**Đối tượng sử dụng** là nhóm vận hành phòng thực hành mạng và sinh viên thực hành kiểm thử cấu hình trong quy trình CI/CD.

**Phạm vi thử nghiệm** gồm sáu máy chạy trong container Linux trên năm mạng nội bộ. Mô hình có máy khách, bộ định tuyến, tường lửa, máy chủ Web, API và PostgreSQL. Phiên bản đầu hỗ trợ IPv4, định tuyến tĩnh và luật TCP xác định rõ nguồn, đích và cổng. Phép thử TCP chỉ xác nhận khả năng kết nối. Việc kiểm tra giao dịch đặt hàng, định tuyến động và triển khai lên mạng thực tế nằm ngoài phạm vi.

### Năm kịch bản và kết quả kỳ vọng

| Mã | Thay đổi so với cấu hình đã duyệt | Kỳ vọng |
| --- | --- | --- |
| S1 | Xóa luật F3 cho phép API truy cập PostgreSQL qua cổng 5432 | Chặn triển khai vì mất kết nối bắt buộc. |
| S2 | Cho phép Web truy cập trực tiếp PostgreSQL | Chặn triển khai vì mở kết nối bị cấm. |
| S3 | Bỏ mạng dữ liệu khỏi danh sách đích của tuyến R1 | Chặn triển khai vì thiếu tuyến bắt buộc. |
| S4 | Ngắt kết nối của API với mạng ứng dụng | Chặn triển khai vì API mất kết nối mạng bắt buộc. |
| S5 | Đổi mã luật F2 thành F2b, giữ nguyên luồng được phép | Cho phép triển khai nếu các kiểm tra đều đạt. Đây là ca đối chứng để phát hiện cảnh báo sai. |

### Cách đo

1. **Xác nhận cấu hình chuẩn.** Kiểm tra đủ sáu luồng TCP, gồm ba luồng phải kết nối được và ba luồng phải bị chặn. Với luồng bị cấm, nhóm sẽ kiểm tra dịch vụ đích, đường đi và bộ đếm gói bị tường lửa chặn. Chỉ riêng việc hết thời gian chờ chưa đủ để kết luận.
2. **So sánh theo cặp.** Chế độ Full chạy cả sáu phép thử. Chế độ Selective luôn chạy các phép thử bắt buộc, gồm cả ba luồng bị cấm, rồi bổ sung các phép thử liên quan đến thay đổi. Nếu tuyến mạng hoặc kết nối vào mạng thay đổi, hay dữ liệu phụ thuộc chưa đủ, hệ thống sẽ chạy đủ sáu phép thử và ghi rõ lý do. Cả hai chế độ đều kiểm tra toàn bộ chính sách.
3. **Giữ điều kiện đo nhất quán.** Mỗi kịch bản có một cặp chạy làm nóng, sau đó đặt mục tiêu thu 10 cặp đo hợp lệ. Nhóm sẽ đảo thứ tự chạy giữa các cặp, giữ nguyên phiên bản mã nguồn, cấu hình, ảnh container và tài nguyên máy ảo. Sau mỗi lượt, nhóm sẽ khôi phục và kiểm tra lại cấu hình chuẩn.
4. **Đánh giá độ chính xác trước hiệu năng.** Đối chiếu kết quả với lỗi đã cài trong S1–S4 và ghi nhận cảnh báo sai ở S5. Đếm riêng các phép thử lỗi mà Selective bỏ sót và các cặp mà Full chặn nhưng Selective cho qua. Nếu thiếu bằng chứng hoặc khôi phục thất bại, hệ thống sẽ báo lỗi và dừng triển khai. Nhóm sẽ ghi lý do và loại cả cặp gặp lỗi hạ tầng khỏi thống kê hiệu năng.
5. **Báo cáo chi phí.** Ghi số phép thử thực chạy, tổng thời gian từ khi đọc cấu hình đến khi khôi phục xong, thời gian CPU và mức sử dụng RAM cao nhất. Báo cáo trung vị, khoảng tứ phân vị và số cặp hợp lệ theo từng kịch bản. Các lượt Selective phải chạy đủ sáu phép thử vẫn được tính vào kết quả.

**Tiêu chí đánh giá.** Mục tiêu là không bỏ sót lỗi trong các cặp đo hợp lệ và giảm được số phép thử ở S5. Nhóm chỉ kết luận có lợi về thời gian nếu số liệu đo từ đầu đến cuối cho thấy điều đó. Kết quả chỉ áp dụng cho mô hình và sáu luồng đã kiểm tra.

## Tiến độ tại mốc D02

Nhóm đã triển khai phần đọc và kiểm tra tham chiếu giữa năm tệp YAML, cùng chức năng so sánh cấu hình theo mã định danh. Với dữ liệu S1, Netlint xác định đúng một thay đổi là xóa F3 và giữ được thông tin luồng cũ từ API đến PostgreSQL qua TCP 5432. Bản D02 ban đầu đạt 67 ca kiểm thử. [Báo cáo rà soát hai ngày đầu](Review-D02.md) ghi kết quả sau khi bổ sung các ca kiểm thử và kiểm tra lab ngoại tuyến.

Đồ thị phụ thuộc, phép thử TCP trong môi trường cô lập và phép đo so sánh hai chế độ thuộc các mốc tiếp theo. Hiện chưa có số liệu thực nghiệm về mức giảm thời gian hoặc tỷ lệ bỏ sót lỗi mạng.
