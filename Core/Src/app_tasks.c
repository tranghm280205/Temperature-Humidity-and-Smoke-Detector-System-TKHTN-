#include "app_tasks.h"
#include "app_types.h"
#include "dht22.h"
#include "lcd_i2c.h"
#include "FreeRTOS.h"
#include "queue.h"
#include "task.h"
#include "cmsis_os.h"
#include "adc.h"
#include "i2c.h"
#include "usart.h"
#include "gpio.h"
#include <stdio.h>
#include <string.h>

extern osSemaphoreId I2cMutexHandle;

static QueueHandle_t s_ui_queue = NULL;
static QueueHandle_t s_comms_queue = NULL;
static uint32_t s_cycles_per_us = 72U;

uint32_t App_GetCyclesPerUs(void)
{
    return (s_cycles_per_us > 0U) ? s_cycles_per_us : 1U;
}

void App_DwtDelayInit(void)
{
    uint32_t per_us = SystemCoreClock / 1000000U;
    s_cycles_per_us = (per_us > 0U) ? per_us : 1U;

    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CYCCNT = 0U;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
}

void App_DelayUs(uint32_t us)
{
    uint32_t start = DWT->CYCCNT;
    uint32_t ticks = us * App_GetCyclesPerUs();
    while ((DWT->CYCCNT - start) < ticks) {
        __NOP();
    }
}

void App_SyncInit(void)
{
    if (s_ui_queue == NULL) {
        s_ui_queue = xQueueCreate(1U, sizeof(SensorPacket_t));
    }
    if (s_comms_queue == NULL) {
        s_comms_queue = xQueueCreate(1U, sizeof(SensorPacket_t));
    }
}

static void UI_InitLcdAuto(LCD_I2C_Handle_t *lcd, uint8_t *out_addr7)
{
    uint16_t addr8 = LCD_I2C_ADDR_7BIT_A;

    if (I2cMutexHandle != NULL) {
        osSemaphoreWait(I2cMutexHandle, osWaitForever);
    }

    uint16_t detected = LCD_I2C_ScanAddress(&hi2c1);
    if (detected != 0U) {
        addr8 = detected;
    }

    LCD_I2C_Init(lcd, &hi2c1, addr8);

    if (I2cMutexHandle != NULL) {
        osSemaphoreRelease(I2cMutexHandle);
    }

    if (out_addr7 != NULL) {
        *out_addr7 = (uint8_t)(addr8 >> 1);
    }
}

static void UI_FormatAndWriteLcd(LCD_I2C_Handle_t *lcd,
                                 const char *raw0,
                                 const char *raw1)
{
    char padded0[17];
    char padded1[17];

    snprintf(padded0, sizeof(padded0), "%-16.16s", raw0);
    snprintf(padded1, sizeof(padded1), "%-16.16s", raw1);

    if (I2cMutexHandle != NULL) {
        if (osSemaphoreWait(I2cMutexHandle, 100U) != osOK) {
            return;
        }
    }

    LCD_I2C_SetCursor(lcd, 0U, 0U);
    LCD_I2C_Print(lcd, padded0);
    LCD_I2C_SetCursor(lcd, 0U, 1U);
    LCD_I2C_Print(lcd, padded1);

    if (I2cMutexHandle != NULL) {
        osSemaphoreRelease(I2cMutexHandle);
    }
}

static void UART_SendStr(const char *s)
{
    size_t len = strlen(s);
    if (len > 0U) {
        HAL_UART_Transmit(&huart1, (uint8_t *)s, (uint16_t)len, 100U);
    }
}

#if (APP_RUN_MODE == APP_MODE_TEST_MQ2) || (APP_RUN_MODE == APP_MODE_NORMAL)
static uint16_t Read_MQ2_Avg(void)
{
    uint32_t sum = 0U;
    uint8_t ok_cnt = 0U;

    for (uint8_t i = 0U; i < 16U; i++) {
        if (HAL_ADC_Start(&hadc1) == HAL_OK) {
            if (HAL_ADC_PollForConversion(&hadc1, 20U) == HAL_OK) {
                sum += (uint32_t)HAL_ADC_GetValue(&hadc1);
                ok_cnt++;
            }
            HAL_ADC_Stop(&hadc1);
        }
    }

    return (ok_cnt > 0U) ? (uint16_t)(sum / ok_cnt) : 0U;
}
#endif

#if (APP_RUN_MODE == APP_MODE_TEST_DHT22) || (APP_RUN_MODE == APP_MODE_NORMAL)
static void Split_TempX10(int16_t temp_x10,
                          const char **sign_out,
                          unsigned int *whole_out,
                          unsigned int *frac_out)
{
    int32_t abs_val = (temp_x10 < 0) ? -(int32_t)temp_x10 : (int32_t)temp_x10;
    *sign_out = (temp_x10 < 0) ? "-" : "";
    *whole_out = (unsigned int)(abs_val / 10);
    *frac_out = (unsigned int)(abs_val % 10);
}
#endif

#if (APP_RUN_MODE == APP_MODE_NORMAL)
static void Set_GreenLed_State(bool alarm)
{
    if (!alarm) {
        /* Normal: keep onboard PC13 LED ON (active low) */
        HAL_GPIO_WritePin(GPIOC, GPIO_PIN_13, GPIO_PIN_RESET);
    } else {
        /* Alarm: blink onboard PC13 LED */
        HAL_GPIO_TogglePin(GPIOC, GPIO_PIN_13);
    }
}

static void Set_Buzzer_State(bool alarm)
{
    if (!alarm) {
#if (BUZZER_ACTIVE_LOW == 1U)
        HAL_GPIO_WritePin(BUZZER_GPIO_Port, BUZZER_GPIO_Pin, GPIO_PIN_SET);
#else
        HAL_GPIO_WritePin(BUZZER_GPIO_Port, BUZZER_GPIO_Pin, GPIO_PIN_RESET);
#endif
        return;
    }

    /* Báo cháy: bíp ngắt quãng 200ms bật / 200ms tắt (không dùng HAL_Delay) */
    bool beep_on = ((HAL_GetTick() / 200U) % 2U) == 0U;
    GPIO_PinState pin_state;
#if (BUZZER_ACTIVE_LOW == 1U)
    pin_state = beep_on ? GPIO_PIN_RESET : GPIO_PIN_SET;
#else
    pin_state = beep_on ? GPIO_PIN_SET : GPIO_PIN_RESET;
#endif
    HAL_GPIO_WritePin(BUZZER_GPIO_Port, BUZZER_GPIO_Pin, pin_state);
}

#endif

void App_TaskSensor_Run(void const *argument)
{
    (void)argument;

#if (APP_RUN_MODE == APP_MODE_NORMAL) //OLD: APP_MODE_NORMAL NEW: APP_MODE_TEST_DHT22
    DHT22_Handle_t dht;
    DHT22_Init(&dht, GPIOA, GPIO_PIN_1);

    // //NEW
    // if (DHT22_CheckIdleHigh(&dht)) {
    //     UART_SendStr("DHT DATA: HIGH\r\n");
    // } else {
    //     UART_SendStr("DHT DATA: LOW\r\n");
    // }

    uint32_t seq_counter = 0U;
    osDelay(1500U);

    for (;;) {
        uint16_t mq2_val = Read_MQ2_Avg();
        DHT22_Status_t st = DHT22_ReadEx(&dht);

        SensorPacket_t pkt;
        pkt.mq2_raw = mq2_val;
        pkt.dht_err = (uint8_t)st;
        pkt.dht_ok = (st == DHT22_OK);
        pkt.temp_x10 = pkt.dht_ok ? dht.temp_x10 : 0;
        pkt.hum_x10 = pkt.dht_ok ? dht.hum_x10 : 0U;
        pkt.seq = ++seq_counter;
        pkt.alarm = ((pkt.dht_ok && pkt.temp_x10 >= TEMP_ALARM_THRESHOLD_X10) ||
                     (pkt.mq2_raw >= MQ2_ALARM_THRESHOLD_RAW));

        if (s_ui_queue != NULL) {
            xQueueOverwrite(s_ui_queue, &pkt);
        }
        if (s_comms_queue != NULL) {
            xQueueOverwrite(s_comms_queue, &pkt);
        }

        osDelay(2000U);
    }
#else
    for (;;) {
        osDelay(1000U);
    }
#endif
}

void App_TaskUI_Run(void const *argument)
{
    (void)argument;
    LCD_I2C_Handle_t lcd;
    uint8_t addr7 = 0x27U;
    char line0[24];
    char line1[24];
    char log_buf[128];

    UI_InitLcdAuto(&lcd, &addr7);

#if (APP_RUN_MODE == APP_MODE_TEST_LCD)
    uint32_t cnt = 0U;
    for (;;) {
        cnt++;
        snprintf(line0, sizeof(line0), "LCD OK Addr:0x%02X", (unsigned int)addr7);
        snprintf(line1, sizeof(line1), "Cnt:%04lu T:%04lus",
                 (unsigned long)cnt,
                 (unsigned long)(cnt / 2U));
        UI_FormatAndWriteLcd(&lcd, line0, line1);
        HAL_GPIO_TogglePin(GPIOC, GPIO_PIN_13);

        snprintf(log_buf, sizeof(log_buf),
                 "[TEST_LCD] addr=0x%02X i2c=%d cnt=%lu\r\n",
                 (unsigned int)addr7,
                 (int)lcd.last_status,
                 (unsigned long)cnt);
        UART_SendStr(log_buf);
        osDelay(500U);
    }

#elif (APP_RUN_MODE == APP_MODE_TEST_MQ2)
    uint32_t cnt = 0U;
    for (;;) {
        cnt++;
        uint16_t raw = Read_MQ2_Avg();
        uint32_t mv = ((uint32_t)raw * 3300U) / 4095U;
        bool fire = (raw >= MQ2_ALARM_THRESHOLD_RAW);

        snprintf(line0, sizeof(line0), "MQ2 Raw:%4u #%02lu",
                 (unsigned int)raw,
                 (unsigned long)(cnt % 100U));
        snprintf(line1, sizeof(line1), "V:%lu.%02luV %-6s",
                 (unsigned long)(mv / 1000U),
                 (unsigned long)((mv % 1000U) / 10U),
                 fire ? "FIRE!" : "OK");
        UI_FormatAndWriteLcd(&lcd, line0, line1);
        HAL_GPIO_TogglePin(GPIOC, GPIO_PIN_13);

        snprintf(log_buf, sizeof(log_buf),
                 "[TEST_MQ2] seq=%lu raw=%u mv=%lu alarm=%u\r\n",
                 (unsigned long)cnt,
                 (unsigned int)raw,
                 (unsigned long)mv,
                 fire ? 1U : 0U);
        UART_SendStr(log_buf);
        osDelay(500U);
    }

#elif (APP_RUN_MODE == APP_MODE_TEST_DHT22)
    DHT22_Handle_t dht;
    DHT22_Init(&dht, GPIOA, GPIO_PIN_1);
    uint32_t cnt = 0U;
    osDelay(1500U);

    for (;;) {
        cnt++;
        DHT22_Status_t st = DHT22_ReadEx(&dht);
        if (st == DHT22_OK) {
            const char *sign = "";
            unsigned int tw = 0U;
            unsigned int tf = 0U;
            Split_TempX10(dht.temp_x10, &sign, &tw, &tf);

            snprintf(line0, sizeof(line0), "T:%s%u.%uC H:%u.%u%%",
                     sign, tw, tf,
                     (unsigned int)(dht.hum_x10 / 10U),
                     (unsigned int)(dht.hum_x10 % 10U));
            snprintf(line1, sizeof(line1), "DHT OK  Cnt:%04lu", (unsigned long)cnt);

            snprintf(log_buf, sizeof(log_buf),
                     "[TEST_DHT22] seq=%lu OK T=%s%u.%u H=%u.%u raw=%02X%02X%02X%02X%02X\r\n",
                     (unsigned long)cnt, sign, tw, tf,
                     (unsigned int)(dht.hum_x10 / 10U),
                     (unsigned int)(dht.hum_x10 % 10U),
                     dht.raw[0], dht.raw[1], dht.raw[2], dht.raw[3], dht.raw[4]);
        } else {
            snprintf(line0, sizeof(line0), "DHT E%u:%-8s",
                     (unsigned int)st,
                     DHT22_StatusShortName(st));
            snprintf(line1, sizeof(line1), "%02X%02X%02X%02X%02X #%03lu",
                     dht.raw[0], dht.raw[1], dht.raw[2], dht.raw[3], dht.raw[4],
                     (unsigned long)(cnt % 1000U));

            snprintf(log_buf, sizeof(log_buf),
                     "[TEST_DHT22] seq=%lu ERR=%u(%s) raw=%02X%02X%02X%02X%02X\r\n",
                     (unsigned long)cnt,
                     (unsigned int)st,
                     DHT22_StatusShortName(st),
                     dht.raw[0], dht.raw[1], dht.raw[2], dht.raw[3], dht.raw[4]);
        }

        UI_FormatAndWriteLcd(&lcd, line0, line1);
        HAL_GPIO_TogglePin(GPIOC, GPIO_PIN_13);
        UART_SendStr(log_buf);
        osDelay(2000U);
    }

#elif (APP_RUN_MODE == APP_MODE_TEST_UART)
    uint32_t tx_cnt = 0U;
    uint32_t rx_cnt = 0U;
    for (;;) {
        tx_cnt++;
        snprintf(log_buf, sizeof(log_buf),
                 "{\"test\":\"uart\",\"seq\":%lu}\r\n",
                 (unsigned long)tx_cnt);
        UART_SendStr(log_buf);

        uint8_t rx = 0U;
        uint8_t guard = 0U;
        while ((guard < 64U) && (HAL_UART_Receive(&huart1, &rx, 1U, (guard == 0U) ? 50U : 5U) == HAL_OK)) {
            rx_cnt++;
            guard++;
        }

        snprintf(line0, sizeof(line0), "UART1 115200bps");
        snprintf(line1, sizeof(line1), "TX:%04lu RX:%04lu",
                 (unsigned long)tx_cnt,
                 (unsigned long)rx_cnt);
        UI_FormatAndWriteLcd(&lcd, line0, line1);
        HAL_GPIO_TogglePin(GPIOC, GPIO_PIN_13);
        osDelay(1000U);
    }

#else
    (void)addr7;
    (void)log_buf;
    bool last_alarm = false;
    SensorPacket_t pkt;

    for (;;) {
        if ((s_ui_queue != NULL) &&
            (xQueueReceive(s_ui_queue, &pkt, pdMS_TO_TICKS(250U)) == pdTRUE)) {
            last_alarm = pkt.alarm;

            if (pkt.dht_ok) {
                const char *sign = "";
                unsigned int tw = 0U;
                unsigned int tf = 0U;
                Split_TempX10(pkt.temp_x10, &sign, &tw, &tf);
                snprintf(line0, sizeof(line0), "T:%s%u.%uC H:%u.%u%%",
                         sign, tw, tf,
                         (unsigned int)(pkt.hum_x10 / 10U),
                         (unsigned int)(pkt.hum_x10 % 10U));
            } else {
                snprintf(line0, sizeof(line0), "DHT E%u  Seq:%04lu",
                         (unsigned int)pkt.dht_err,
                         (unsigned long)(pkt.seq % 10000U));
            }

            if (pkt.alarm) {
                snprintf(line1, sizeof(line1), "FIRE! Gas:%4u", (unsigned int)pkt.mq2_raw);
            } else {
                snprintf(line1, sizeof(line1), "OK    Gas:%4u", (unsigned int)pkt.mq2_raw);
            }

            UI_FormatAndWriteLcd(&lcd, line0, line1);
        }

        Set_GreenLed_State(last_alarm);
        Set_Buzzer_State(last_alarm);
    }
#endif
}

void App_TaskComms_Run(void const *argument)
{
    (void)argument;

#if (APP_RUN_MODE == APP_MODE_NORMAL)
    char json_buf[160];
    SensorPacket_t pkt;

    for (;;) {
        if ((s_comms_queue != NULL) &&
            (xQueueReceive(s_comms_queue, &pkt, portMAX_DELAY) == pdTRUE)) {
            const char *sign = "";
            unsigned int tw = 0U;
            unsigned int tf = 0U;
            Split_TempX10(pkt.temp_x10, &sign, &tw, &tf);

            int len = snprintf(
                json_buf, sizeof(json_buf),
                "{\"seq\":%lu,\"t\":%s%u.%u,\"h\":%u.%u,\"mq2\":%u,\"dht_ok\":%u,\"dht_err\":%u,\"alarm\":%u}\r\n",
                (unsigned long)pkt.seq,
                sign, tw, tf,
                (unsigned int)(pkt.hum_x10 / 10U),
                (unsigned int)(pkt.hum_x10 % 10U),
                (unsigned int)pkt.mq2_raw,
                (unsigned int)(pkt.dht_ok ? 1U : 0U),
                (unsigned int)pkt.dht_err,
                (unsigned int)(pkt.alarm ? 1U : 0U)
            );

            if (len > 0) {
                UART_SendStr(json_buf);
            }
        }
    }
#else
    for (;;) {
        osDelay(1000U);
    }
#endif
}
