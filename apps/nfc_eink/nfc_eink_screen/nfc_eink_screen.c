#include "nfc_eink_screen_i.h"
#include "goodisplay/eink_goodisplay_i.h"
#include "waveshare/eink_waveshare_i.h"
#include "../badge.h"
#include <flipper_format/flipper_format.h>
#include <storage/storage.h>
#include <core/memmgr_heap.h>

static size_t read_profile(FlipperFormat* ff) {
    FuriString* name = furi_string_alloc();
    uint32_t version, vendor, width, height;
    size_t found = 0;
    if(flipper_format_read_header(ff, name, &version) && version == 1 &&
       furi_string_equal_str(name, "Flipper NFC Eink screen") &&
       flipper_format_read_uint32(ff, "Manufacturer type", &vendor, 1) &&
       flipper_format_read_string(ff, "Screen name", name) &&
       flipper_format_read_uint32(ff, "Width", &width, 1) &&
       flipper_format_read_uint32(ff, "Height", &height, 1)) {
        for(size_t i = 1; i <= nfc_eink_profile_count(); ++i) {
            const NfcEinkScreenInfo* profile = nfc_eink_profile(i);
            if(profile->width == width && profile->height == height &&
               profile->screen_manufacturer == vendor && furi_string_equal_str(name, profile->name)) {
                found = i;
                break;
            }
        }
    }
    furi_string_free(name);
    return found;
}

size_t ink_file_profile(const char* path) {
    Storage* storage = furi_record_open(RECORD_STORAGE);
    FlipperFormat* ff = flipper_format_buffered_file_alloc(storage);
    size_t id = flipper_format_buffered_file_open_existing(ff, path) ? read_profile(ff) : 0;
    flipper_format_free(ff);
    furi_record_close(RECORD_STORAGE);
    return id;
}

static bool read_pixels(NfcEinkScreen* screen, const char* path) {
    Storage* storage = furi_record_open(RECORD_STORAGE);
    FlipperFormat* ff = flipper_format_buffered_file_alloc(storage);
    FuriString* key = furi_string_alloc();
    size_t row_bytes = (screen->profile->height + 7u) / 8u;
    uint32_t stride, total;
    bool valid = flipper_format_buffered_file_open_existing(ff, path) &&
                 nfc_eink_profile(read_profile(ff)) == screen->profile &&
                 flipper_format_read_uint32(ff, "Data block size", &stride, 1) &&
                 flipper_format_read_uint32(ff, "Data total", &total, 1) &&
                 stride == row_bytes && total == stride * screen->profile->width;
    for(size_t i = 0; valid && i < screen->profile->width; ++i) {
        furi_string_printf(key, "Block %u", (unsigned)i);
        valid = flipper_format_read_hex(
            ff, furi_string_get_cstr(key), screen->pixels + i * stride, stride);
    }
    furi_string_free(key);
    flipper_format_free(ff);
    furi_record_close(RECORD_STORAGE);
    return valid;
}

static void render_badge(NfcEinkScreen* screen) {
    const size_t width = screen->profile->width, height = screen->profile->height;
    const size_t stride = (height + 7) / 8;
    const size_t scale = MAX(1u, MIN(width / BADGE_WIDTH, height / BADGE_HEIGHT));
    const size_t left = (width - BADGE_WIDTH * scale) / 2;
    const size_t top = (height - BADGE_HEIGHT * scale) / 2;
    for(size_t x = 0; x < BADGE_WIDTH * scale; ++x) {
        for(size_t y = 0; y < BADGE_HEIGHT * scale; ++y) {
            uint8_t value = badge_bitmap[(y / scale) * (BADGE_WIDTH / 8) + (x / scale) / 8];
            if(!(value & (0x80u >> ((x / scale) % 8)))) {
                size_t bit = height - 1 - (top + y);
                screen->pixels[(left + x) * stride + bit / 8] &= ~(0x80u >> (bit % 8));
            }
        }
    }
}

NfcEinkScreen* ink_prepare(const NfcEinkScreenInfo* profile, const char* path, const char** error) {
    const size_t bytes = (size_t)profile->width * ((profile->height + 7u) / 8u);
    size_t blocks = (bytes + profile->data_block_size - 1) / profile->data_block_size;
    size_t padded = blocks * profile->data_block_size;
    if(memmgr_heap_get_max_free_block() < padded + 8192) {
        *error = "Not enough free RAM\nfor this display.";
        return NULL;
    }
    NfcEinkScreen* screen = calloc(1, sizeof(NfcEinkScreen));
    screen->profile = profile;
    screen->block_total = blocks;
    screen->pixels = malloc(padded);
    memset(screen->pixels, 0xff, padded);
    if(!*path) {
        render_badge(screen);
    } else if(!read_pixels(screen, path)) {
        *error = "Image missing, changed\nor incomplete.\nSelect the image again.";
        ink_free(screen);
        return NULL;
    }
    atomic_init(&screen->status, InkWaiting);
    return screen;
}

void ink_start(NfcEinkScreen* screen, Nfc* nfc) {
    screen->tx_buf = bit_buffer_alloc(300);
    screen->rx_buf = bit_buffer_alloc(300);
    NfcGenericCallback callback;
    if(screen->profile->screen_manufacturer == NfcEinkManufacturerWaveshare) {
        NfcEinkWaveshareSpecificContext* ctx = calloc(1, sizeof(*ctx));
        ctx->poller_state = EinkWavesharePollerStateInit;
        screen->driver = ctx;
        screen->poller = nfc_poller_alloc(nfc, NfcProtocolIso14443_3a);
        callback = eink_waveshare_poller_callback;
    } else {
        NfcEinkScreenSpecificGoodisplayContext* ctx = calloc(1, sizeof(*ctx));
        ctx->poller_state = EinkGoodisplayPollerStateSendC2Cmd;
        screen->driver = ctx;
        screen->poller = nfc_poller_alloc(nfc, NfcProtocolIso14443_4a);
        callback = eink_goodisplay_poller_callback;
    }
    nfc_poller_start(screen->poller, callback, screen);
}

void ink_free(NfcEinkScreen* screen) {
    if(screen->poller) {
        nfc_poller_stop(screen->poller);
        nfc_poller_free(screen->poller);
        bit_buffer_free(screen->rx_buf);
        bit_buffer_free(screen->tx_buf);
        free(screen->driver);
    }
    free(screen->pixels);
    free(screen);
}
