#pragma once
#include "fake_sdk.h"
typedef struct Version Version;
const Version* furi_hal_version_get_firmware_version(void);
const uint8_t* furi_hal_version_get_ble_mac(void);
const uint8_t* furi_hal_version_uid(void);
size_t furi_hal_version_uid_size(void);
