# Báo Cáo Khảo Sát, Sửa Lỗi và Kiểm Tra Phần Cứng (STM32 + ESP32)

**Project:** `DHT22_STM32` (STM32F103C8T6 + LCD 16x2 I2C + MQ-2 + DHT22 + ESP32 UART-to-UDP)  
**Ngày kiểm tra:** 18/12/2026  

---

## 1. Hiện tượng lỗi ban đầu

- LCD 16x2 qua module I2C hiển thị `DHT Err ...` liên tục.
- Dòng cảnh báo `FIRE! Gas:...` hiển thị giá trị cố định, không cập nhật theo thời gian.
- LED `PC13` nháy liên tục (tình trạng `alarm == true` kéo dài).

---

## 2. Tổng hợp các lỗi lập trình đã phát hiện và khắc phục

### A. Phía STM32 (`Core/Inc`, `Core/Src`)

| STT | Mức độ | File | Lỗi ban đầu | Nguyên nhân / Hậu quả | Cách đã sửa |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Nghiêm trọng | `Core/Src/app_tasks.c`, `Core/Src/freertos.c`, `Core/Inc/app_tasks.h` | `TaskUI` và `TaskComms` cùng đọc chung 1 `SensorQueueHandle` | Queue FreeRTOS đọc là xóa (không broadcast). `TaskUI` timeout `250 ms` bị đẩy xuống sau `TaskComms` (`osWaitForever`) nên `TaskComms` chiếm gần hết gói tin → **LCD đứng hình giá trị cũ**. | Tạo 2 queue 1 phần tử riêng (`s_ui_queue`, `s_comms_queue`) trong `App_SyncInit()` và phát dữ liệu bằng `xQueueOverwrite()`. |
| 2 | Nghiêm trọng | `Core/Src/app_tasks.c` | `s_ring_buf` không xóa giá trị cũ khi `dht_ok == false` | Khi đọc DHT22 lỗi, gói tin vẫn giữ nhiệt độ/độ ẩm cũ từ chu kỳ trước. | Reset `pkt.temp_x10 = 0`, `pkt.hum_x10 = 0U` khi `dht_ok == false`. |
| 3 | Nghiêm trọng | `Core/Src/dht22.c`, `Core/Inc/dht22.h` | Đọc 40 bit DHT22 không khóa ngắt | Ngắt SysTick & TIM4 (`1 kHz`) xen ngang giữa các xung `26–70 µs` làm lệch timing và timeout. | Bọc pha bắt tay và đọc 40 bit bằng `taskENTER_CRITICAL()` / `taskEXIT_CRITICAL()` (fallback `PRIMASK` nếu scheduler chưa chạy). |
| 4 | Nghiêm trọng | `Core/Src/dht22.c` | Gọi `HAL_GPIO_Init()` giữa cửa sổ đáp ứng `20–40 µs` (build `-O0`) | Tốn thêm `~25–45 µs`, dễ lỡ sườn phản hồi LOW của DHT22. | Chuyển chiều `PA1` trực tiếp qua thanh ghi `CRL`/`CRH` (`DHT22_SetPinModeFast`: `0x7U` Output OD 50 MHz ↔ `0x8U` Input Pull-Up). |
| 5 | Nghiêm trọng | `Core/Src/dht22.c` | Vòng lặp `DHT22_WaitLevel()` gọi `HAL_GPIO_ReadPin()` + `App_DelayUs(1)` | Chia `SystemCoreClock / 1000000U` mỗi vòng, sai số lớn ở `-O0`; chỉ trả `bool` nên không biết lỗi ở bước nào. | Đổi sang đo trực tiếp chu kỳ `DWT->CYCCNT` (`DHT22_WaitLevelCycles`), tăng xung Start lên `2000 µs`, đo độ rộng xung HIGH từng bit (ngưỡng `> 45 µs` là bit `1`), bổ sung mã lỗi chi tiết `DHT22_Status_t` (`E1..E7`). |
| 6 | Cao | `Core/Src/adc.c`, `Core/Src/app_tasks.c` | `SamplingTime = ADC_SAMPLETIME_1CYCLE_5` và thiếu calibration ADC1 | Thời gian lấy mẫu quá ngắn (`0.125 µs` ở 12 MHz) so với trở kháng nguồn MQ-2; sai lệch ADC khi chưa calibration. | Tăng lên `ADC_SAMPLETIME_239CYCLES_5`, gọi `HAL_ADCEx_Calibration_Start(&hadc1)` trong `USER CODE BEGIN ADC1_Init 2`, và đọc trung bình 16 mẫu (`Read_MQ2_Avg()`). |
| 7 | Cao | `Core/Src/main.c`, `Core/Src/app_tasks.c` | `App_DwtDelayInit()` gọi bên trong `TaskSensor` | Nếu tách/tắt `TaskSensor` khi test riêng LCD, `App_DelayUs()` sẽ treo. Chân `PA1` khởi tạo mức LOW. | Chuyển `App_DwtDelayInit()` vào `main.c` trước `MX_FREERTOS_Init()` và đặt `PA1` ở mức `HIGH` (`GPIO_PIN_SET`) khi khởi động. |
| 8 | Trung bình | `Core/Src/app_tasks.c` | Dùng `snprintf` với `%.1f` ở cả 2 task | `_printf_float` của `newlib-nano` dùng `malloc`/`_sbrk` không thread-safe trong FreeRTOS và tốn stack. | Bỏ `%f`, chuyển sang số nguyên `temp_x10` / `hum_x10` và tách phần nguyên/thập phân bằng `Split_TempX10()`. |
| 9 | Trung bình | `Core/Src/lcd_i2c.c`, `Core/Inc/lcd_i2c.h` | Không tự dò địa chỉ I2C và bỏ qua mã trả về `HAL_I2C_Master_Transmit` | Khó chẩn đoán khi sai địa chỉ (`0x27` / `0x3F`) hoặc lỗi bus I2C. | Thêm `LCD_I2C_ScanAddress()` tự dò (`0x27`, `0x3F`, `0x20..0x27`, `0x38..0x3F`) và lưu `last_status`. |
| 10 | Trung bình | `Core/Src/freertos.c` | `vApplicationStackOverflowHook()` rỗng | Khi tràn stack task FreeRTOS sẽ âm thầm hỏng RAM mà không dừng lại. | Thêm `taskDISABLE_INTERRUPTS(); for(;;){}` trong hook để bẫy dừng. |
| 11 | Hỗ trợ test | `Core/Inc/app_types.h`, `Core/Src/app_tasks.c` | Không có chế độ test từng ngoại vi | Khó cô lập lỗi LCD / MQ-2 / DHT22 / UART. | Thêm macro `APP_RUN_MODE` gồm 5 chế độ: `TEST_LCD (1)`, `TEST_MQ2 (2)`, `TEST_DHT22 (3)`, `TEST_UART (4)`, `NORMAL (5)`. |

### B. Phía ESP32 (`esp32_uart_test/src/main.cpp`)

| STT | Mức độ | Lỗi ban đầu | Hậu quả | Cách đã sửa |
| :--- | :--- | :--- | :--- | :--- |
| 1 | Cao | `ensureWifiConnected()` gọi vòng `while` chờ `10 s` trong `loop()` | Khi mất Wi-Fi, ESP32 bị đứng 10 giây không đọc `Serial2`, gây dồn gói UART từ STM32. | Đổi sang cơ chế không chặn (`ensureWifiNonBlocking()`), chỉ thử kết nối lại mỗi `15000 ms` trong nền. Chỉ chờ tối đa `5 s` một lần duy nhất trong `setup()`. |
| 2 | Cao | Ký tự thừa `69` ở cuối file (dòng 96) | Lỗi biên dịch `esp32_uart_test/src/main.cpp`. | Đã xóa ký tự thừa. |
| 3 | Hỗ trợ test | Không có phản hồi chiều ESP32 → STM32 | Không kiểm tra được đường RX (`GPIO17 -> PA10`) ở `TEST_UART`. | Khi nhận gói bắt đầu bằng `{"test":"uart"`, ESP32 gửi lại `ACK` qua `Serial2`. |

---

## 3. Cấu hình phần cứng và thông số biên dịch

### Thiết bị kết nối thực tế
- **ST-Link V2**: `SN: 37FF71064E57343678C91E43`, `FW: V2J48S7`, `VDD: 3.30V`, `Device ID: 0x410` (`STM32F101/F102/F103 Medium-density`).
- **ESP32**: `ESP32-D0WD-V3 (rev v3.1)`, `MAC: 70:4b:ca:5d:b6:80`, cổng `COM3` (CP210x), IP Wi-Fi `192.168.1.95`.
- **Laptop (PC Receiver)**: Wi-Fi `P12.6` (90%), IPv4 `192.168.1.230`, lắng nghe UDP cổng `5005`.

### Tài nguyên sử dụng (build thực tế)
- **ESP32 (`esp32doit-devkit-v1`, PlatformIO Release)**:
  - RAM: `45064 / 327680 B` (`13.8%`)
  - Flash: `733973 / 1310720 B` (`56.0%`)
- **STM32 (`Debug`, GCC ARM)**:
  - Stage 1 (`APP_MODE_TEST_LCD`): RAM `11816 B / 20 KB` (`57.70%`), FLASH `41328 B / 64 KB` (`63.06%`)
  - Stage 2 (`APP_MODE_TEST_MQ2`): RAM `11816 B / 20 KB` (`57.70%`), FLASH `42608 B / 64 KB` (`65.01%`)
  - Stage 3 (`APP_MODE_TEST_DHT22`): RAM `11816 B / 20 KB` (`57.70%`), FLASH `44592 B / 64 KB` (`68.04%`)
  - Stage 4 (`APP_MODE_TEST_UART`): RAM `11816 B / 20 KB` (`57.70%`), FLASH `41680 B / 64 KB` (`63.60%`)
  - Stage 5 (`APP_MODE_NORMAL`, **bản đang nạp trên mạch**): RAM `11816 B / 20 KB` (`57.70%`), FLASH `46072 B / 64 KB` (`70.30%`)

---

## 4. Kết quả kiểm tra thực tế từng giai đoạn (đã nạp & xác minh trên mạch)

### Giai đoạn 1 — `APP_MODE_TEST_LCD` (`1U`): **ĐẠT**
- Log thực tế trên `COM3` sau khi nạp ESP32 không chặn:
```text
[18:48:01.666] [UART RX] [TEST_LCD] addr=0x27 i2c=0 cnt=1490
[18:48:02.182] [UART RX] [TEST_LCD] addr=0x27 i2c=0 cnt=1491
[18:48:02.698] [UART RX] [TEST_LCD] addr=0x27 i2c=0 cnt=1492
[18:48:03.227] [UART RX] [TEST_LCD] addr=0x27 i2c=0 cnt=1493
[18:48:03.741] [UART RX] [TEST_LCD] addr=0x27 i2c=0 cnt=1494
[18:48:04.242] [UART RX] [TEST_LCD] addr=0x27 i2c=0 cnt=1495
```
- **Kết luận:** LCD I2C tự nhận địa chỉ `0x27`, truyền I2C ổn định (`i2c=0` = `HAL_OK`), chu kỳ cập nhật đúng `~500 ms`.

### Giai đoạn 2 — `APP_MODE_TEST_MQ2` (`2U`): **PHÁT HIỆN BẤT THƯỜNG PHẦN CỨNG**
- Nạp STM32 và xác minh (`Download verified successfully`).
- Log thực tế thu đồng thời từ `COM3` và UDP `192.168.1.230:5005`:
```text
[23:59:08.665] [COM3] [UART RX] [TEST_MQ2] seq=42 raw=4092 mv=3297 alarm=1
[23:59:09.193] [COM3] [UART RX] [TEST_MQ2] seq=43 raw=4005 mv=3227 alarm=1
[23:59:09.707] [COM3] [UART RX] [TEST_MQ2] seq=44 raw=4089 mv=3295 alarm=1
[23:59:10.225] [COM3] [UART RX] [TEST_MQ2] seq=45 raw=4005 mv=3227 alarm=1
[23:59:10.728] [COM3] [UART RX] [TEST_MQ2] seq=46 raw=4092 mv=3297 alarm=1
[23:59:11.246] [COM3] [UART RX] [TEST_MQ2] seq=47 raw=4003 mv=3225 alarm=1
[23:59:11.763] [COM3] [UART RX] [TEST_MQ2] seq=48 raw=4091 mv=3296 alarm=1
[23:59:11.765] [UDP 192.168.1.95:56019] [TEST_MQ2] seq=48 raw=4091 mv=3296 alarm=1
[23:59:12.284] [COM3] [UART RX] [TEST_MQ2] seq=49 raw=4004 mv=3226 alarm=1
[23:59:12.289] [UDP 192.168.1.95:56019] [TEST_MQ2] seq=49 raw=4004 mv=3226 alarm=1
[23:59:12.816] [UDP 192.168.1.95:56019] [TEST_MQ2] seq=50 raw=4091 mv=3296 alarm=1
```
- **Kết luận:** ADC1 hoạt động và giá trị cập nhật thực tế; tuy nhiên **`raw` đang bão hòa ở mức `4003..4092` (~`3.23V..3.30V`)** nên luôn vượt ngưỡng `MQ2_ALARM_THRESHOLD_RAW = 1800` → luôn kích hoạt `alarm=1` (`FIRE!`). Hiện tượng dao động xen kẽ `~4091` ↔ `~4004` mỗi `500 ms` khớp với chu kỳ đảo LED `PC13` (ảnh hưởng nhỏ tới nguồn `3.3V`/`VDDA`).

### Giai đoạn 3 — `APP_MODE_TEST_DHT22` (`3U`): **PHÁT HIỆN LỖI `ERR=2 (NoRspL)`**
- Nạp STM32 và xác minh (`Download verified successfully`).
- Log thực tế thu từ `COM3` và UDP `192.168.1.230:5005`:
```text
[23:59:53.323] [UDP 192.168.1.95:56019] ... [TEST_DHT22] seq=1 ERR=2(NoRspL) raw=0000000000
[23:59:55.360] [UDP 192.168.1.95:56019] [TEST_DHT22] seq=2 ERR=2(NoRspL) raw=0000000000
[23:59:57.399] [UDP 192.168.1.95:56019] [TEST_DHT22] seq=3 ERR=2(NoRspL) raw=0000000000
[23:59:59.432] [UDP 192.168.1.95:56019] [TEST_DHT22] seq=4 ERR=2(NoRspL) raw=0000000000
```
- **Kết luận:** Đường dữ liệu `PA1` trở về mức `HIGH` bình thường sau khi thả bus (không bị `ERR=1 BusLow`), nhưng cảm biến **không kéo `LOW` phản hồi trong `120 µs`** (`ERR=2 NoRspL`, `raw=0000000000`).

### Giai đoạn 4 — `APP_MODE_TEST_UART` (`4U`): **ĐẠT**
- Nạp STM32 và xác minh (`Download verified successfully`).
- Log thực tế trên `COM3` và UDP `192.168.1.230:5005`:
```text
[00:00:35.829] [UDP 192.168.1.95:58770] {"test":"uart","seq":2}
[00:00:35.871] [COM3] [UART RX] {"test":"uart","seq":2}
[00:00:35.871] [COM3] [UDP TX] OK
[00:00:36.866] [UDP 192.168.1.95:58770] {"test":"uart","seq":3}
[00:00:37.905] [UDP 192.168.1.95:58770] {"test":"uart","seq":4}
[00:00:38.953] [UDP 192.168.1.95:58770] {"test":"uart","seq":5}
[00:00:39.988] [UDP 192.168.1.95:58770] {"test":"uart","seq":6}
```
- **Kết luận:** Đường truyền UART STM32 (`PA9`) → ESP32 (`GPIO16`) và Wi-Fi UDP ESP32 (`192.168.1.95`) → PC (`192.168.1.230:5005`) hoạt động liên tục, không rớt gói.

### Giai đoạn 5 — `APP_MODE_NORMAL` (`5U`, đang nạp trên STM32): **PHẦN MỀM ĐẠT**
- Đã nạp đồng thời ESP32 (PlatformIO) và STM32 (`APP_MODE_NORMAL`, `Download verified successfully`).
- Log thực tế ở trạng thái ổn định (gửi JSON mỗi `2 s` đồng bộ ra LCD, `COM3`, và Wi-Fi UDP tới PC):
```text
[00:01:31.218] [UDP 192.168.1.95:58770] {"seq":14,"t":0.0,"h":0.0,"mq2":4005,"dht_ok":0,"dht_err":2,"alarm":1}
[00:01:31.219] [COM3] [UART RX] {"seq":14,"t":0.0,"h":0.0,"mq2":4005,"dht_ok":0,"dht_err":2,"alarm":1}
[00:01:31.219] [COM3] [UDP TX] OK
[00:01:33.239] [UDP 192.168.1.95:58770] {"seq":15,"t":0.0,"h":0.0,"mq2":4005,"dht_ok":0,"dht_err":2,"alarm":1}
[00:01:33.303] [COM3] [UART RX] {"seq":15,"t":0.0,"h":0.0,"mq2":4005,"dht_ok":0,"dht_err":2,"alarm":1}
[00:01:33.303] [COM3] [UDP TX] OK
[00:01:35.233] [UDP 192.168.1.95:58770] {"seq":16,"t":0.0,"h":0.0,"mq2":4003,"dht_ok":0,"dht_err":2,"alarm":1}
[00:01:35.392] [COM3] [UART RX] {"seq":16,"t":0.0,"h":0.0,"mq2":4003,"dht_ok":0,"dht_err":2,"alarm":1}
[00:01:35.392] [COM3] [UDP TX] OK
```
- **Lưu ý nhỏ khi reset STM32:** Trong lúc reset phần mềm khi nạp lại firmware, chân `PA9` thả nổi có thể tạo vài byte rác ở đầu gói `seq=1`; từ `seq=2` trở đi dữ liệu JSON hoàn toàn sạch.

---

## 5. Khuyến nghị kiểm tra phần cứng để hệ thống báo giá trị đúng

Phần mềm FreeRTOS, LCD I2C, UART và Wi-Fi UDP giữa **STM32 ↔ ESP32 ↔ PC** đã hoạt động ổn định. Hai điểm cần kiểm tra trên mạch thật:

1. **Cảm biến DHT22 (`ERR=2 NoRspL`):**
   - Kiểm tra dây `DATA` có nối đúng chân **`PA1`** và chung **`GND`** với STM32 không.
   - Kiểm tra nguồn **`VCC`** của module DHT22 (thử cấp `3.3V` hoặc `5V` đúng loại module; một số module 3 chân bị lỏng chân jumper hoặc hư IC).
   - Xác nhận chắc chắn cảm biến là **DHT22 / AM2302** (nếu là **DHT11**, cần tăng xung Start từ `2000 µs` lên `>= 18000 µs` và đổi cách giải mã 5 byte).
2. **Cảm biến MQ-2 (`raw ≈ 4004`, `~3.23V`, luôn `alarm=1`):**
   - Kiểm tra dây nối vào **`PA0`** là chân **`AO`** (Analog Out), không phải **`DO`** (Digital Out — vốn giữ mức cao cố định khi không kích hoạt ngưỡng).
   - Đo điện áp thực tế tại chân `PA0` bằng đồng hồ VOM: nếu MQ-2 cấp `5V` và `AO` xuất `> 3.3V`, cần mắc **cầu phân áp** (ví dụ `10kΩ` / `10kΩ` hoặc `10kΩ` / `20kΩ`) để tránh bão hòa và bảo vệ chân ADC `PA0` của STM32.

---

## 6. Cách xem dữ liệu trực tiếp trên PC qua Wi-Fi UDP

Chạy script nhận gói có sẵn tại `esp32_uart_test/pc_receiver/udp_logger.py`:

```powershell
python -u esp32_uart_test\pc_receiver\udp_logger.py
```

Dữ liệu JSON từ STM32 (gửi qua ESP32 `192.168.1.95` → PC `192.168.1.230:5005`) sẽ hiển thị trực tiếp mỗi `2 giây` song song với màn hình LCD 16x2.
