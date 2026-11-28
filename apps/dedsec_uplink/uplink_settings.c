#include "uplink_settings.h"

#include <storage/storage.h>
#include <flipper_format/flipper_format.h>

#define SETTINGS_PATH   APP_DATA_PATH(".uplink.settings")
#define SETTINGS_HEADER "DedSec Uplink Settings"
#define SETTINGS_VER    1

void uplink_settings_default(UplinkSettings* s) {
    memset(s, 0, sizeof(*s));
    s->vibro = 1;
    s->led = 1;
    s->backlight = 1;
    s->cmd_vibro = 1;
    s->indicators = IndicatorsBars;
    s->theme = ThemeNormal;
    s->font = FontNormal;
    s->orientation = OrientationHorizontal;
    s->auto_update = 0;
    s->tabs[0] = ScreenSys;
    s->tabs[1] = ScreenCodex;
    s->tabs[2] = ScreenClaude;
    s->tabs[3] = ScreenCmd;
}

static uint32_t clamp(uint32_t v, uint32_t hi) {
    return v > hi ? hi : v;
}

void uplink_settings_load(UplinkSettings* s) {
    uplink_settings_default(s);
    Storage* storage = furi_record_open(RECORD_STORAGE);
    FlipperFormat* ff = flipper_format_file_alloc(storage);
    FuriString* header = furi_string_alloc();
    uint32_t ver = 0, v = 0;
    do {
        if(!flipper_format_file_open_existing(ff, SETTINGS_PATH)) break;
        if(!flipper_format_read_header(ff, header, &ver)) break;
        if(furi_string_cmp_str(header, SETTINGS_HEADER)) break;

        // every key is optional (files from older versions lack the newer ones)
#define RD(key, field, hi)                           \
    if(flipper_format_read_uint32(ff, key, &v, 1)) { \
        s->field = clamp(v, hi);                     \
    }                                                \
    flipper_format_rewind(ff);
        RD("Vibro", vibro, 1);
        RD("Led", led, 1);
        RD("Backlight", backlight, 1);
        RD("CmdVibro", cmd_vibro, 1);
        RD("Indicators", indicators, 1);
        RD("Theme", theme, 1);
        RD("Font", font, 3);
        RD("Orientation", orientation, 1);
        RD("AutoUpdate", auto_update, 1);
#undef RD
        uint32_t tabs[5]; /* Older files can have a fifth slot and a retired screen. */
        uint16_t count = 5;
        if(!flipper_format_read_uint32(ff, "Tabs", tabs, count)) {
            flipper_format_rewind(ff);
            count = TAB_SLOTS;
            if(!flipper_format_read_uint32(ff, "Tabs", tabs, count)) break;
        }
        if(count == TAB_SLOTS) {
            for(size_t i = 0; i < TAB_SLOTS; i++)
                s->tabs[i] = tabs[i] < ScreenIdCount ? tabs[i] : ScreenOff;
        } else {
            /* Keep every visible tab, including a tab in the old fifth slot. */
            uint8_t dest = 0;
            bool used[ScreenOff] = {false};
            memset(s->tabs, ScreenOff, sizeof(s->tabs));
            for(uint16_t i = 0; i < count; i++) {
                uint32_t tab = tabs[i];
                if(tab >= ScreenOff || used[tab]) continue;
                used[tab] = true;
                s->tabs[dest++] = tab;
            }
        }
    } while(false);
    furi_string_free(header);
    flipper_format_free(ff);
    furi_record_close(RECORD_STORAGE);
}

void uplink_settings_save(const UplinkSettings* s) {
    Storage* storage = furi_record_open(RECORD_STORAGE);
    FlipperFormat* ff = flipper_format_file_alloc(storage);
    do {
        if(!flipper_format_file_open_always(ff, SETTINGS_PATH)) break;
        if(!flipper_format_write_header_cstr(ff, SETTINGS_HEADER, SETTINGS_VER)) break;
        uint32_t v;
#define WR(key, value)                              \
    v = (value);                                    \
    flipper_format_write_uint32(ff, key, &v, 1);
        WR("Vibro", s->vibro);
        WR("Led", s->led);
        WR("Backlight", s->backlight);
        WR("CmdVibro", s->cmd_vibro);
        WR("Indicators", s->indicators);
        WR("Theme", s->theme);
        WR("Font", s->font);
        WR("Orientation", s->orientation);
        WR("AutoUpdate", s->auto_update);
#undef WR
        uint32_t tabs[TAB_SLOTS];
        for(int i = 0; i < TAB_SLOTS; i++)
            tabs[i] = s->tabs[i];
        flipper_format_write_uint32(ff, "Tabs", tabs, TAB_SLOTS);
    } while(false);
    flipper_format_free(ff);
    furi_record_close(RECORD_STORAGE);
}
