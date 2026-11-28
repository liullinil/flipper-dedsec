#pragma once

#include <furi_hal_region.h>

/* Internal firmware API. Only permanently allocated ROM profiles can be passed
 * to these setters. NULL removes the manual overlay. */
const FuriHalRegion* furi_hal_region_get_auto(void);
void furi_hal_region_set_auto_static(const FuriHalRegion* region);
void furi_hal_region_set_override(const FuriHalRegion* region);
bool furi_hal_region_equal(const FuriHalRegion* a, const FuriHalRegion* b);
