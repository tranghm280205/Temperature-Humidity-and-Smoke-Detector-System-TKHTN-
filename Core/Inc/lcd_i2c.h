#ifndef LCD_I2C_H
#define LCD_I2C_H

#include "stm32f1xx_hal.h"
#include <stdint.h>

#define LCD_I2C_ADDR_7BIT_A  (0x27U << 1)
#define LCD_I2C_ADDR_7BIT_B  (0x3FU << 1)

typedef struct {
    I2C_HandleTypeDef *hi2c;
    uint16_t           addr;
    uint8_t            backlight;
    HAL_StatusTypeDef  last_status;
} LCD_I2C_Handle_t;

uint16_t LCD_I2C_ScanAddress(I2C_HandleTypeDef *hi2c);
void LCD_I2C_Init(LCD_I2C_Handle_t *lcd, I2C_HandleTypeDef *hi2c, uint16_t addr);
void LCD_I2C_Clear(LCD_I2C_Handle_t *lcd);
void LCD_I2C_SetCursor(LCD_I2C_Handle_t *lcd, uint8_t col, uint8_t row);
void LCD_I2C_Print(LCD_I2C_Handle_t *lcd, const char *str);

#endif /* LCD_I2C_H */
