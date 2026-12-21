#ifndef APP_TYPES_H
#define APP_TYPES_H

#include <stdint.h>
#include <stdbool.h>

#define APP_MODE_TEST_LCD    1U
#define APP_MODE_TEST_MQ2    2U
#define APP_MODE_TEST_DHT22  3U
#define APP_MODE_TEST_UART   4U
#define APP_MODE_NORMAL      5U

#ifndef APP_RUN_MODE
#define APP_RUN_MODE         APP_MODE_NORMAL
#endif

#define TEMP_ALARM_THRESHOLD_C    50.0f
#define TEMP_ALARM_THRESHOLD_X10  500
#define MQ2_ALARM_THRESHOLD_RAW   650U
/* Buzzer MH-FMD (Active-Low: LOW = ON, HIGH = OFF) */
#define BUZZER_GPIO_Port          GPIOB
#define BUZZER_GPIO_Pin           GPIO_PIN_5
#define BUZZER_ACTIVE_LOW         1U

typedef struct {
    int16_t  temp_x10;
    uint16_t hum_x10;
    uint16_t mq2_raw;
    uint8_t  dht_err;
    bool     dht_ok;
    bool     alarm;
    uint32_t seq;
} SensorPacket_t;

void App_DwtDelayInit(void);
void App_DelayUs(uint32_t us);
uint32_t App_GetCyclesPerUs(void);

#endif /* APP_TYPES_H */
