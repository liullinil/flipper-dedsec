#pragma once

#include <furi_hal_region.h>
#include <stddef.h>

#define RECORD_REGION_PROFILES "region_profiles"

/* Valid from region startup. Descriptors and their strings are immutable.
 * select() persists the selection before changing the active TX policy. */
typedef struct {
    const char* (*get_selected)(void);
    bool (*select)(const char* id);
    size_t (*count)(void);
    const char* (*id)(size_t index);
    const char* (*label)(size_t index);
    const FuriHalRegion* (*preview)(size_t index);
} RegionProfiles;
