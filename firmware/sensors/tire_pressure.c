#include "tpms_radio.h"
#include "tpms_session.h"
#include "tpms_store.h"

#include <furi.h>
#include <gui/gui.h>
#include <gui/view_port.h>
#include <input/input.h>

/* Only the current session's readings are held in RAM. Sensor numbers are
   positions in that session, so the display doesn't need permanent serials. */
typedef struct {
    FuriMutex* lock;
    FuriMessageQueue* keys;
    TpmsStore store;
    uint8_t selected;
    uint8_t slot;
    bool radio_ready;
} TirePressure;

static void receive_frame(const TpmsFrame* frame, float rssi, void* context) {
    TirePressure* app = context;
    furi_mutex_acquire(app->lock, FuriWaitForever);
    tpms_store_update(&app->store, frame, (int16_t)(rssi * 10), furi_get_tick());
    furi_mutex_release(app->lock);
}

static void draw(Canvas* canvas, void* context) {
    TirePressure* app = context;
    char line[40];
    furi_mutex_acquire(app->lock, FuriWaitForever);
    canvas_set_font(canvas, FontSecondary);
    snprintf(line, sizeof(line), "%s  %s", app->slot < 2 ? "433.92 MHz" : "315 MHz",
             (app->slot & 1) ? "OOK" : "FSK");
    canvas_draw_str(canvas, 2, 10, line);
    canvas_draw_line(canvas, 0, 13, 127, 13);
    if(!app->radio_ready || !app->store.count) {
        canvas_set_font(canvas, FontPrimary);
        canvas_draw_str(canvas, 3, 33, app->radio_ready ? "Listening for tires" : "Radio unavailable");
        canvas_set_font(canvas, FontSecondary);
        canvas_draw_str(canvas, 3, 45, app->radio_ready ? "Waiting for a sensor frame" : "Back to close");
    } else {
        const TpmsSensor* sensor = &app->store.items[app->selected];
        snprintf(line, sizeof(line), "Sensor %u/%u  %s", app->selected + 1, app->store.count,
                 tpms_protocol_label(sensor->protocol));
        canvas_draw_str(canvas, 2, 24, line);
        char pressure[20] = "-- kPa";
        char temperature[14] = "-- C";
        if(sensor->have & TPMS_HAS_PRESSURE)
            snprintf(pressure, sizeof(pressure), "%ld kPa", (long)(sensor->pressure_kpa_x100 / 100));
        if(sensor->have & TPMS_HAS_TEMP)
            snprintf(temperature, sizeof(temperature), "%d C", (int)sensor->temperature_c);
        snprintf(line, sizeof(line), "%s    %s", pressure, temperature);
        canvas_set_font(canvas, FontPrimary);
        canvas_draw_str(canvas, 2, 39, line);
        canvas_set_font(canvas, FontSecondary);
        unsigned long age = (furi_get_tick() - sensor->last_tick) / furi_ms_to_ticks(1000);
        snprintf(line, sizeof(line), "Received %lu s ago", age);
        canvas_draw_str(canvas, 2, 50, line);
    }
    canvas_draw_str(canvas, 2, 63, "Up/Dn: band   L/R: tire");
    furi_mutex_release(app->lock);
}

static void input(InputEvent* event, void* context) {
    TirePressure* app = context;
    if(event->type == InputTypeShort) furi_message_queue_put(app->keys, &event->key, 0);
}

int32_t tire_pressure_app(void* context) {
    UNUSED(context);
    TirePressure* app = calloc(1, sizeof(TirePressure));
    app->lock = furi_mutex_alloc(FuriMutexTypeNormal);
    app->keys = furi_message_queue_alloc(8, sizeof(InputKey));
    TpmsSession* session = tpms_session_alloc();
    tpms_session_set_frame_callback(session, receive_frame, app);
    app->radio_ready = tpms_session_start(session, tpms_slot_frequency(0), tpms_slot_modulation(0));
    ViewPort* view = view_port_alloc();
    view_port_draw_callback_set(view, draw, app);
    view_port_input_callback_set(view, input, app);
    Gui* gui = furi_record_open(RECORD_GUI);
    gui_add_view_port(gui, view, GuiLayerFullscreen);
    uint32_t last_draw = furi_get_tick();
    for(;;) {
        InputKey key;
        if(furi_message_queue_get(app->keys, &key, app->radio_ready ? 0 : 50) == FuriStatusOk) {
            if(key == InputKeyBack) break;
            furi_mutex_acquire(app->lock, FuriWaitForever);
            if((key == InputKeyUp || key == InputKeyDown) && app->radio_ready) {
                uint8_t slot = (app->slot + (key == InputKeyUp ? 1 : TPMS_SLOT_COUNT - 1)) %
                               TPMS_SLOT_COUNT;
                if(tpms_session_retune(session, tpms_slot_frequency(slot), tpms_slot_modulation(slot)))
                    app->slot = slot;
            } else if((key == InputKeyRight || key == InputKeyLeft) && app->store.count) {
                app->selected = (app->selected + (key == InputKeyRight ? 1 : app->store.count - 1)) %
                                app->store.count;
            }
            furi_mutex_release(app->lock);
            view_port_update(view);
        }
        if(app->radio_ready) tpms_session_pump(session, 25);
        uint32_t now = furi_get_tick();
        if(now - last_draw >= furi_ms_to_ticks(250)) {
            view_port_update(view);
            last_draw = now;
        }
    }
    gui_remove_view_port(gui, view);
    view_port_free(view);
    furi_record_close(RECORD_GUI);
    tpms_session_free(session);
    furi_message_queue_free(app->keys);
    furi_mutex_free(app->lock);
    free(app);
    return 0;
}
