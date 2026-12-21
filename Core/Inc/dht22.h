#ifndef DHT22_H
#define DHT22_H

#include "main.h"
#include <stdbool.h>
#include <stdint.h>

typedef enum {
    DHT22_OK = 0,
    DHT22_ERR_BUS_STUCK_LOW = 1,
    DHT22_ERR_NO_RESP_LOW = 2,
    DHT22_ERR_NO_RESP_HIGH = 3,
    DHT22_ERR_NO_DATA_START = 4,
    DHT22_ERR_BIT_LOW_TIMEOUT = 5,
    DHT22_ERR_BIT_HIGH_TIMEOUT = 6,
    DHT22_ERR_CHECKSUM = 7
} DHT22_Status_t;

typedef struct {
    GPIO_TypeDef  *port;
    uint16_t       pin;
    float          temperature_c;
    float          humidity_rh;
    int16_t        temp_x10;
    uint16_t       hum_x10;
    uint8_t        raw[5];
    DHT22_Status_t last_status;
} DHT22_Handle_t;

void DHT22_Init(DHT22_Handle_t *dev, GPIO_TypeDef *port, uint16_t pin);
DHT22_Status_t DHT22_ReadEx(DHT22_Handle_t *dev);
bool DHT22_Read(DHT22_Handle_t *dev);
const char *DHT22_StatusShortName(DHT22_Status_t status);
// //NEW
// bool DHT22_CheckIdleHigh(DHT22_Handle_t *dev);

#endif /* DHT22_H */
