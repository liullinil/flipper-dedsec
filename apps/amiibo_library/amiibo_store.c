#include "amiibo_store.h"

#include <nfc/nfc_device.h>
#include <nfc/protocols/mf_ultralight/mf_ultralight.h>
#include <toolbox/crc32_calc.h>
#include <toolbox/stream/buffered_file_stream.h>
#include <string.h>
#include <strings.h>

#define LINK_DIR EXT_PATH("apps_data/amiibo_library")

static bool valid_id(const char* id) {
    return strlen(id) == 16 && strspn(id, "0123456789abcdef") == 16;
}

static bool valid_path(const char* path) {
    size_t length = strlen(path);
    return length > 4 && strncmp(path, EXT_PATH(""), sizeof(EXT_PATH("")) - 1) == 0 &&
           strcasecmp(path + length - 4, ".nfc") == 0 && strcspn(path, "\r\n\t") == length;
}

bool amiibo_file_id(Storage* storage, const char* nfc_path, char id[17]) {
    id[0] = 0;
    if(!valid_path(nfc_path) || !storage_file_exists(storage, nfc_path)) return false;

    /* NFC resumes a saved .shd before loading the original .nfc. Check the exact
       data it will present, including game progress written on a previous visit. */
    FuriString* effective = furi_string_alloc_set_str(nfc_path);
    if(furi_string_end_with_str(effective, ".nfc")) {
        furi_string_left(effective, furi_string_size(effective) - 4);
        furi_string_cat_str(effective, ".shd");
        if(!storage_file_exists(storage, furi_string_get_cstr(effective))) {
            furi_string_set_str(effective, nfc_path);
        }
    }
    NfcDevice* device = nfc_device_alloc();
    bool valid = false;
    if(nfc_device_load(device, furi_string_get_cstr(effective)) &&
       nfc_device_get_protocol(device) == NfcProtocolMfUltralight) {
        const MfUltralightData* tag = nfc_device_get_data(device, NfcProtocolMfUltralight);
        if(tag->type == MfUltralightTypeNTAG215 && tag->pages_total == 135 &&
           tag->pages_read > 22 && tag->pages_read <= tag->pages_total) {
            static const char hex[] = "0123456789abcdef";
            /* Public model ID is stored on pages 21 and 22. The UID identifies
               an individual tag, not the character in the catalog. */
            for(size_t i = 0; i < 8; ++i) {
                uint8_t byte = tag->page[21 + i / 4].data[i % 4];
                id[2 * i] = hex[byte >> 4];
                id[2 * i + 1] = hex[byte & 15];
            }
            id[16] = 0;
            valid = strcmp(id, "0000000000000000") != 0 && strcmp(id, "ffffffffffffffff") != 0;
        }
    }
    nfc_device_free(device);
    furi_string_free(effective);
    if(!valid) id[0] = 0;
    return valid;
}

static FuriString* link_filename(const char* id) {
    return furi_string_alloc_printf(LINK_DIR "/%s.links", id);
}

bool amiibo_linked_path(Storage* storage, const char* id, FuriString* path) {
    furi_string_reset(path);
    if(!valid_id(id)) return false;
    FuriString* filename = link_filename(id);
    Stream* stream = buffered_file_stream_alloc(storage);
    if(buffered_file_stream_open(stream, furi_string_get_cstr(filename), FSAM_READ, FSOM_OPEN_EXISTING)) {
        FuriString* line = furi_string_alloc();
        while(stream_read_line(stream, line)) {
            size_t length = furi_string_size(line);
            if(length < 11 || furi_string_get_char(line, length - 1) != '\n') continue;
            furi_string_left(line, length - 1);
            const char* record = furi_string_get_cstr(line);
            const char* candidate = record + 9;
            if(record[8] != '\t' || !valid_path(candidate)) continue;
            char checksum[9];
            snprintf(checksum, sizeof(checksum), "%08lx",
                     (unsigned long)crc32_calc_buffer(0, candidate, strlen(candidate)));
            if(strncmp(record, checksum, 8) == 0) furi_string_set_str(path, candidate);
        }
        if(buffered_file_stream_get_error(stream) != FSE_OK) furi_string_reset(path);
        furi_string_free(line);
    }
    buffered_file_stream_close(stream);
    stream_free(stream);
    furi_string_free(filename);
    return !furi_string_empty(path);
}

AmiiboLinkResult amiibo_link_file(Storage* storage, const char* id, const char* nfc_path) {
    char actual_id[17];
    if(!valid_id(id) || !amiibo_file_id(storage, nfc_path, actual_id)) return AmiiboLinkInvalidFile;
    if(strcmp(id, actual_id) != 0) return AmiiboLinkWrongFigure;
    if(!storage_simply_mkdir(storage, EXT_PATH("apps_data")) ||
       !storage_simply_mkdir(storage, LINK_DIR)) return AmiiboLinkStorageError;

    FuriString* current = furi_string_alloc();
    bool already_linked = amiibo_linked_path(storage, id, current) &&
                          furi_string_equal_str(current, nfc_path);
    furi_string_free(current);
    if(already_linked) return AmiiboLinkOk;

    /* Append a complete checksummed record. An interrupted relink leaves the
       preceding valid record usable. The leading newline separates a torn tail. */
    FuriString* filename = link_filename(id);
    FuriString* record = furi_string_alloc_printf(
        "\n%08lx\t%s\n", (unsigned long)crc32_calc_buffer(0, nfc_path, strlen(nfc_path)), nfc_path);
    File* file = storage_file_alloc(storage);
    size_t size = furi_string_size(record);
    bool saved = storage_file_open(file, furi_string_get_cstr(filename), FSAM_WRITE, FSOM_OPEN_APPEND) &&
                 storage_file_write(file, furi_string_get_cstr(record), size) == size &&
                 storage_file_sync(file);
    bool closed = storage_file_close(file);
    storage_file_free(file);
    furi_string_free(record);
    furi_string_free(filename);
    return saved && closed ? AmiiboLinkOk : AmiiboLinkStorageError;
}
