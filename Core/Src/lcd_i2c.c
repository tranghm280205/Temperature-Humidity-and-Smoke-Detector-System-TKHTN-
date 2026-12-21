#include "lcd_i2c.h"
#include "app_types.h"

#define LCD_BACKLIGHT 0x08U
#define LCD_ENABLE    0x04U
#define LCD_RS_CMD    0x00U
#define LCD_RS_DATA   0x01U

static void LCD_WriteByteRaw(LCD_I2C_Handle_t *lcd, uint8_t val)
{
    uint8_t payload = (uint8_t)(val | lcd->backlight);
    lcd->last_status = HAL_I2C_Master_Transmit(lcd->hi2c, lcd->addr, &payload, 1U, 50U);
}

static void LCD_PulseEnable(LCD_I2C_Handle_t *lcd, uint8_t data)
{
    LCD_WriteByteRaw(lcd, (uint8_t)(data | LCD_ENABLE));
    App_DelayUs(2U);
    LCD_WriteByteRaw(lcd, (uint8_t)(data & ~LCD_ENABLE));
    App_DelayUs(50U);
}

static void LCD_Send4Bits(LCD_I2C_Handle_t *lcd, uint8_t nibble, uint8_t mode)
{
    uint8_t packet = (uint8_t)((nibble & 0xF0U) | mode | lcd->backlight);
    LCD_PulseEnable(lcd, packet);
}

static void LCD_SendByte(LCD_I2C_Handle_t *lcd, uint8_t byte_val, uint8_t mode)
{
    LCD_Send4Bits(lcd, (uint8_t)(byte_val & 0xF0U), mode);
    LCD_Send4Bits(lcd, (uint8_t)((byte_val << 4) & 0xF0U), mode);
}

uint16_t LCD_I2C_ScanAddress(I2C_HandleTypeDef *hi2c)
{
    static const uint8_t preferred[] = {0x27U, 0x3FU};
    for (uint8_t i = 0U; i < 2U; i++) {
        uint16_t addr8 = (uint16_t)preferred[i] << 1;
        if (HAL_I2C_IsDeviceReady(hi2c, addr8, 2U, 20U) == HAL_OK) {
            return addr8;
        }
    }

    for (uint8_t a = 0x20U; a <= 0x27U; a++) {
        uint16_t addr8 = (uint16_t)a << 1;
        if (HAL_I2C_IsDeviceReady(hi2c, addr8, 2U, 20U) == HAL_OK) {
            return addr8;
        }
    }

    for (uint8_t a = 0x38U; a <= 0x3FU; a++) {
        uint16_t addr8 = (uint16_t)a << 1;
        if (HAL_I2C_IsDeviceReady(hi2c, addr8, 2U, 20U) == HAL_OK) {
            return addr8;
        }
    }

    return 0U;
}

void LCD_I2C_Init(LCD_I2C_Handle_t *lcd, I2C_HandleTypeDef *hi2c, uint16_t addr)
{
    lcd->hi2c = hi2c;
    lcd->addr = addr;
    lcd->backlight = LCD_BACKLIGHT;
    lcd->last_status = HAL_OK;

    HAL_Delay(50);
    LCD_Send4Bits(lcd, 0x30U, LCD_RS_CMD);
    HAL_Delay(5);
    LCD_Send4Bits(lcd, 0x30U, LCD_RS_CMD);
    App_DelayUs(150U);
    LCD_Send4Bits(lcd, 0x30U, LCD_RS_CMD);
    App_DelayUs(100U);
    LCD_Send4Bits(lcd, 0x20U, LCD_RS_CMD);
    App_DelayUs(100U);

    LCD_SendByte(lcd, 0x28U, LCD_RS_CMD); /* 4-bit, 2 lines, 5x8 dots */
    LCD_SendByte(lcd, 0x0CU, LCD_RS_CMD); /* Display ON, Cursor OFF */
    LCD_SendByte(lcd, 0x06U, LCD_RS_CMD); /* Entry mode increment */
    LCD_I2C_Clear(lcd);
}

void LCD_I2C_Clear(LCD_I2C_Handle_t *lcd)
{
    LCD_SendByte(lcd, 0x01U, LCD_RS_CMD);
    HAL_Delay(2);
}

void LCD_I2C_SetCursor(LCD_I2C_Handle_t *lcd, uint8_t col, uint8_t row)
{
    static const uint8_t row_offsets[] = {0x00U, 0x40U};
    if (row > 1U) row = 1U;
    if (col > 15U) col = 15U;
    LCD_SendByte(lcd, (uint8_t)(0x80U | (row_offsets[row] + col)), LCD_RS_CMD);
}

void LCD_I2C_Print(LCD_I2C_Handle_t *lcd, const char *str)
{
    while (*str != '\0') {
        LCD_SendByte(lcd, (uint8_t)(*str), LCD_RS_DATA);
        str++;
    }
}
