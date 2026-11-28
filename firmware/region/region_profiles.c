#include "region_profiles.h"

#include <furi.h>
#include <region/region_profile_hal.h>
#include <storage/storage.h>
#include <toolbox/crc32_calc.h>
#include <string.h>

typedef struct {
    const char* id;
    const char* label;
    const FuriHalRegion* region;
} RegionProfileEntry;

#include "profile_catalog.inc"

static const FuriHalRegion full_region = {
    .country_code = "HW",
    .bands_count = 3,
    .bands = {{300000000, 348000000, 12, 50},
              {387000000, 464000000, 12, 50},
              {779000000, 928000000, 12, 50}},
};
static const RegionProfileEntry modes[] = {
    {"AUTO", "Automatic", NULL}, {"FULL", "Full hardware bands", &full_region}};

/* The two files alternate so an interrupted flash write leaves the previous
 * selection readable. On devices without this setting the stock profile wins. */
static const char* const slot_paths[] = {INT_PATH(".tx_profile.a"), INT_PATH(".tx_profile.b")};
typedef struct {
    uint32_t generation;
    char id[5];
    uint8_t version;
    uint8_t reserved[2];
    uint32_t crc;
} ProfileSlot;
_Static_assert(sizeof(ProfileSlot) == 16, "Unexpected profile storage layout");

static FuriMutex* settings_mutex;
static const RegionProfileEntry* selected = &modes[0];
static uint32_t current_generation;
static size_t next_slot;

static size_t profile_count(void) {
    return COUNT_OF(modes) + COUNT_OF(region_country_profiles);
}

static const RegionProfileEntry* profile_at(size_t index) {
    if(index < COUNT_OF(modes)) return &modes[index];
    if(index < profile_count()) return &region_country_profiles[index - COUNT_OF(modes)];
    return NULL;
}

static const RegionProfileEntry* profile_find(const char* id) {
    if(!id) return NULL;
    for(size_t i = 0; i < profile_count(); i++) {
        const RegionProfileEntry* profile = profile_at(i);
        if(strcmp(id, profile->id) == 0) return profile;
    }
    return NULL;
}

static const char* profile_id(size_t index) {
    const RegionProfileEntry* profile = profile_at(index);
    return profile ? profile->id : NULL;
}

static const char* profile_label(size_t index) {
    const RegionProfileEntry* profile = profile_at(index);
    return profile ? profile->label : NULL;
}

static const FuriHalRegion* profile_preview(size_t index) {
    const RegionProfileEntry* profile = profile_at(index);
    if(!profile) return NULL;
    return index == 0 ? furi_hal_region_get_auto() : profile->region;
}

static uint32_t slot_crc(const ProfileSlot* value) {
    return crc32_calc_buffer(0, value, offsetof(ProfileSlot, crc));
}

static bool slot_read(Storage* storage, size_t index, ProfileSlot* value) {
    File* file = storage_file_alloc(storage);
    bool ok = storage_file_open(file, slot_paths[index], FSAM_READ, FSOM_OPEN_EXISTING) &&
              storage_file_size(file) == sizeof(*value) &&
              storage_file_read(file, value, sizeof(*value)) == sizeof(*value) &&
              value->version == 1 && value->id[sizeof(value->id) - 1] == '\0' &&
              value->crc == slot_crc(value) && profile_find(value->id);
    storage_file_close(file);
    storage_file_free(file);
    return ok;
}

static bool slot_write(Storage* storage, size_t index, const ProfileSlot* value) {
    File* file = storage_file_alloc(storage);
    bool ok = storage_file_open(file, slot_paths[index], FSAM_WRITE, FSOM_CREATE_ALWAYS) &&
              storage_file_write(file, value, sizeof(*value)) == sizeof(*value) &&
              storage_file_sync(file);
    bool closed = storage_file_close(file);
    storage_file_free(file);
    ProfileSlot check;
    return ok && closed && slot_read(storage, index, &check) &&
           memcmp(&check, value, sizeof(check)) == 0;
}

static const char* profile_selected(void) {
    furi_mutex_acquire(settings_mutex, FuriWaitForever);
    const char* id = selected->id;
    furi_mutex_release(settings_mutex);
    return id;
}

static bool profile_select(const char* id) {
    const RegionProfileEntry* profile = profile_find(id);
    if(!profile) return false;
    furi_mutex_acquire(settings_mutex, FuriWaitForever);
    bool ok = true;
    if(profile != selected) {
        Storage* storage = furi_record_open(RECORD_STORAGE);
        ProfileSlot value = {.generation = current_generation + 1, .version = 1};
        strlcpy(value.id, id, sizeof(value.id));
        value.crc = slot_crc(&value);
        ok = slot_write(storage, next_slot, &value);
        furi_record_close(RECORD_STORAGE);
        if(ok) {
            selected = profile;
            current_generation = value.generation;
            next_slot ^= 1;
            furi_hal_region_set_override(profile->region);
        }
    }
    furi_mutex_release(settings_mutex);
    return ok;
}

static const RegionProfiles service = {
    .get_selected = profile_selected,
    .select = profile_select,
    .count = profile_count,
    .id = profile_id,
    .label = profile_label,
    .preview = profile_preview,
};

void region_profiles_init(Storage* storage) {
    settings_mutex = furi_mutex_alloc(FuriMutexTypeNormal);
    bool loaded = false;
    for(size_t i = 0; i < COUNT_OF(slot_paths); i++) {
        ProfileSlot value;
        if(slot_read(storage, i, &value) &&
           (!loaded || (int32_t)(value.generation - current_generation) > 0)) {
            selected = profile_find(value.id);
            current_generation = value.generation;
            next_slot = i ^ 1;
            loaded = true;
        }
    }
    furi_hal_region_set_override(selected->region);
    furi_record_create(RECORD_REGION_PROFILES, (void*)&service);
}

/* Most automatic provisions exactly match a ROM snapshot; re-use it for the
 * legacy HAL API which exposes its regions as borrowed pointers. */
void region_profiles_provision(FuriHalRegion* incoming) {
    const RegionProfileEntry* profile = profile_find(incoming->country_code);
    const FuriHalRegion* rom = profile ? profile->region : NULL;
    if(rom && furi_hal_region_equal(rom, incoming)) {
        furi_hal_region_set_auto_static(rom);
        free(incoming);
        return;
    }
    furi_hal_region_set(incoming);
}
