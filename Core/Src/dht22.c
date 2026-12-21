#include "dht22.h"
#include "app_types.h"
#include "FreeRTOS.h"
#include "task.h"
#include <string.h>

static void DHT22_SetPinModeFast(GPIO_TypeDef *port, uint16_t pin, uint32_t cnf_mode)
{
    uint32_t pin_idx = (uint32_t)__builtin_ctz((unsigned int)pin);
    volatile uint32_t *cr;
    uint32_t shift;

    if (pin_idx < 8U) {
        cr = &port->CRL;
        shift = pin_idx * 4U;
    } else {
        cr = &port->CRH;
        shift = (pin_idx - 8U) * 4U;
    }

    *cr = (*cr & ~(0xFU << shift)) | ((cnf_mode & 0xFU) << shift);
    if (cnf_mode == 0x8U) {
        /* Enable internal pull-up when configured as input with pull */
        port->BSRR = pin;
    }
}

static bool DHT22_WaitLevelCycles(const GPIO_TypeDef *port,
                                  uint16_t pin,
                                  bool target_high,
                                  uint32_t timeout_ticks)
{
    uint32_t start = DWT->CYCCNT;
    while (((port->IDR & pin) != 0U) != target_high) {
        if ((DWT->CYCCNT - start) >= timeout_ticks) {
            return false;
        }
    }
    return true;
}

static bool DHT22_EnterCritical(uint32_t *saved_primask)
{
    if (xTaskGetSchedulerState() == taskSCHEDULER_RUNNING) {
        taskENTER_CRITICAL();
        return true;
    }
    *saved_primask = __get_PRIMASK();
    __disable_irq();
    return false;
}

static void DHT22_ExitCritical(bool used_rtos, uint32_t saved_primask)
{
    if (used_rtos) {
        taskEXIT_CRITICAL();
    } else {
        __set_PRIMASK(saved_primask);
    }
}

void DHT22_Init(DHT22_Handle_t *dev, GPIO_TypeDef *port, uint16_t pin)
{
    dev->port = port;
    dev->pin = pin;
    dev->temperature_c = 0.0f;
    dev->humidity_rh = 0.0f;
    dev->temp_x10 = 0;
    dev->hum_x10 = 0;
    dev->last_status = DHT22_OK;
    memset(dev->raw, 0, sizeof(dev->raw));

    DHT22_SetPinModeFast(dev->port, dev->pin, 0x8U);
}

DHT22_Status_t DHT22_ReadEx(DHT22_Handle_t *dev)
{
    uint8_t data[5] = {0};
    uint32_t cycles_per_us = App_GetCyclesPerUs();
    uint32_t saved_primask = 0U;
    bool used_rtos;
    DHT22_Status_t err = DHT22_OK;

    memset(dev->raw, 0, sizeof(dev->raw));

    /* Drive bus LOW for 2000 us to start DHT22 transmission */
    dev->port->BRR = dev->pin;
    DHT22_SetPinModeFast(dev->port, dev->pin, 0x7U); /* Output Open-Drain 50 MHz */
    App_DelayUs(2000U);

    used_rtos = DHT22_EnterCritical(&saved_primask);

    /* Release bus and switch directly to Input Pull-Up without HAL overhead */
    dev->port->BSRR = dev->pin;
    DHT22_SetPinModeFast(dev->port, dev->pin, 0x8U);

    if (!DHT22_WaitLevelCycles(dev->port, dev->pin, true, 50U * cycles_per_us)) {
        err = DHT22_ERR_BUS_STUCK_LOW;
    } else if (!DHT22_WaitLevelCycles(dev->port, dev->pin, false, 120U * cycles_per_us)) {
        err = DHT22_ERR_NO_RESP_LOW; //OLD: 120U NEW: 200U
    } else if (!DHT22_WaitLevelCycles(dev->port, dev->pin, true, 140U * cycles_per_us)) {
        err = DHT22_ERR_NO_RESP_HIGH;
    } else if (!DHT22_WaitLevelCycles(dev->port, dev->pin, false, 140U * cycles_per_us)) {
        err = DHT22_ERR_NO_DATA_START;
    } else {
        for (uint8_t bit = 0U; bit < 40U; bit++) {
            if (!DHT22_WaitLevelCycles(dev->port, dev->pin, true, 100U * cycles_per_us)) {
                err = DHT22_ERR_BIT_LOW_TIMEOUT;
                break;
            }
            uint32_t t0 = DWT->CYCCNT;
            if (!DHT22_WaitLevelCycles(dev->port, dev->pin, false, 120U * cycles_per_us)) {
                err = DHT22_ERR_BIT_HIGH_TIMEOUT;
                break;
            }
            uint32_t high_ticks = DWT->CYCCNT - t0;
            uint8_t byte_idx = (uint8_t)(bit / 8U);
            data[byte_idx] <<= 1;
            if (high_ticks > (45U * cycles_per_us)) {
                data[byte_idx] |= 0x01U;
            }
        }
    }

    DHT22_ExitCritical(used_rtos, saved_primask);

    memcpy(dev->raw, data, sizeof(data));
    if (err != DHT22_OK) {
        dev->last_status = err;
        return err;
    }

    uint8_t sum = (uint8_t)(data[0] + data[1] + data[2] + data[3]);
    if (sum != data[4]) {
        dev->last_status = DHT22_ERR_CHECKSUM;
        return DHT22_ERR_CHECKSUM;
    }

    uint16_t raw_rh = (uint16_t)(((uint16_t)data[0] << 8) | data[1]);
    uint16_t raw_t_u = (uint16_t)(((uint16_t)data[2] << 8) | data[3]);
    int16_t signed_t = (int16_t)(raw_t_u & 0x7FFFU);
    if ((raw_t_u & 0x8000U) != 0U) {
        signed_t = (int16_t)(-signed_t);
    }

    dev->hum_x10 = raw_rh;
    dev->temp_x10 = signed_t;
    dev->humidity_rh = (float)raw_rh / 10.0f;
    dev->temperature_c = (float)signed_t / 10.0f;
    dev->last_status = DHT22_OK;
    return DHT22_OK;
}

bool DHT22_Read(DHT22_Handle_t *dev)
{
    return (DHT22_ReadEx(dev) == DHT22_OK);
}

const char *DHT22_StatusShortName(DHT22_Status_t status)
{
    switch (status) {
        case DHT22_OK:                   return "OK";
        case DHT22_ERR_BUS_STUCK_LOW:    return "BusLow";
        case DHT22_ERR_NO_RESP_LOW:      return "NoRspL";
        case DHT22_ERR_NO_RESP_HIGH:     return "NoRspH";
        case DHT22_ERR_NO_DATA_START:    return "NoStrt";
        case DHT22_ERR_BIT_LOW_TIMEOUT:  return "BitLoT";
        case DHT22_ERR_BIT_HIGH_TIMEOUT: return "BitHiT";
        case DHT22_ERR_CHECKSUM:         return "Cksum";
        default:                         return "Unk";
    }
}

// //NEW
// bool DHT22_CheckIdleHigh(DHT22_Handle_t *dev)
// {
//     DHT22_SetPinModeFast(dev->port, dev->pin, 0x8U);

//     App_DelayUs(10U);

//     return ((dev->port->IDR & dev->pin) != 0U);
// }