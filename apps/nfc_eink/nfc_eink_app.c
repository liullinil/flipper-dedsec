#include "nfc_eink_screen/nfc_eink_screen_i.h"
#include <dialogs/dialogs.h>
#include <gui/gui.h>
#include <gui/modules/submenu.h>
#include <gui/modules/widget.h>
#include <gui/view_dispatcher.h>
#include <notification/notification_messages.h>
#include <storage/storage.h>
#include <toolbox/saved_struct.h>

#define IMAGE_DIR EXT_PATH("nfc_eink")
#define FAVORITE_PATH IMAGE_DIR "/.dedsec-quick"
#define FAVORITE_MAGIC 0xE4

typedef struct {
    uint8_t profile;
    char path[256]; /* Empty selects the built-in Operator artwork. */
} InkFavorite;

typedef enum {
    Home,
    Profiles,
    Status,
} InkPage;

enum {
    EventWrite = 20,
    EventChooseProfile,
    EventChooseImage,
};

typedef struct {
    Gui* gui;
    DialogsApp* dialogs;
    NotificationApp* notifications;
    Nfc* nfc;
    ViewDispatcher* dispatcher;
    Submenu* menu;
    Widget* widget;
    InkPage page;
    InkFavorite favorite;
    NfcEinkScreen* screen;
    uint32_t last_status;
    uint32_t last_change;
} InkApp;

static void menu_click(void* context, uint32_t item) {
    InkApp* app = context;
    view_dispatcher_send_custom_event(app->dispatcher, item);
}

static void show_home(InkApp* app) {
    app->page = Home;
    submenu_reset(app->menu);
    const NfcEinkScreenInfo* profile = nfc_eink_profile(app->favorite.profile);
    submenu_set_header(app->menu, profile ? profile->name : "DedSec Ink");
    if(profile) {
        const char* name = strrchr(app->favorite.path, '/');
        FuriString* label = furi_string_alloc_printf("Write %s", name ? name + 1 : "Operator");
        submenu_add_item(app->menu, furi_string_get_cstr(label), EventWrite, menu_click, app);
        furi_string_free(label);
    }
    submenu_add_item(app->menu, "Operator badge...", EventChooseProfile, menu_click, app);
    submenu_add_item(app->menu, "Choose .eink image...", EventChooseImage, menu_click, app);
    view_dispatcher_switch_to_view(app->dispatcher, 0);
}

static void show_profiles(InkApp* app) {
    app->page = Profiles;
    submenu_reset(app->menu);
    submenu_set_header(app->menu, "Operator / display model");
    for(size_t i = 1; i <= nfc_eink_profile_count(); ++i)
        submenu_add_item(app->menu, nfc_eink_profile(i)->name, i, menu_click, app);
    submenu_set_selected_item(app->menu, app->favorite.profile);
}

static void message(InkApp* app, const char* title, const char* body) {
    DialogMessage* msg = dialog_message_alloc();
    dialog_message_set_header(msg, title, 64, 1, AlignCenter, AlignTop);
    dialog_message_set_text(msg, body, 64, 30, AlignCenter, AlignCenter);
    dialog_message_set_buttons(msg, NULL, "OK", NULL);
    dialog_message_show(app->dialogs, msg);
    dialog_message_free(msg);
}

static void set_favorite(InkApp* app, uint8_t profile, const char* path) {
    InkFavorite next = {.profile = profile};
    if(strlen(path) >= sizeof(next.path)) {
        message(app, "Path too long", "Use a shorter filename.");
        return;
    }
    memcpy(next.path, path, strlen(path) + 1);
    if(!saved_struct_save(FAVORITE_PATH, &next, sizeof(next), FAVORITE_MAGIC, 1)) {
        message(app, "SD card error", "Could not save quick pick.");
        return;
    }
    app->favorite = next;
    show_home(app);
}

static void choose_image(InkApp* app) {
    FuriString* base = furi_string_alloc_set(IMAGE_DIR);
    FuriString* selected = furi_string_alloc();
    DialogsFileBrowserOptions opts;
    dialog_file_browser_set_basic_options(&opts, ".eink", NULL);
    opts.base_path = IMAGE_DIR;
    if(dialog_file_browser_show(app->dialogs, selected, base, &opts)) {
        const char* path = furi_string_get_cstr(selected);
        size_t profile = ink_file_profile(path);
        if(profile) {
            set_favorite(app, profile, path);
        } else {
            message(app, "Unsupported image", "Choose a saved image for\na supported display.");
        }
    }
    furi_string_free(selected);
    furi_string_free(base);
}

static void status_view(InkApp* app, const char* title, const char* body) {
    widget_reset(app->widget);
    widget_add_string_element(app->widget, 64, 12, AlignCenter, AlignCenter, FontPrimary, title);
    widget_add_string_multiline_element(
        app->widget, 64, 39, AlignCenter, AlignCenter, FontSecondary, body);
    view_dispatcher_switch_to_view(app->dispatcher, 1);
}

static void tick(void* context) {
    InkApp* app = context;
    if(!app->screen) return;
    unsigned status = atomic_load(&app->screen->status);
    uint32_t now = furi_get_tick();
    if(status == app->last_status) {
        if(status == InkWaiting || now - app->last_change < furi_ms_to_ticks(30000)) return;
        status = InkError;
    }
    app->last_status = status;
    app->last_change = now;
    if(status == InkDone || status == InkError) {
        ink_free(app->screen);
        app->screen = NULL;
        bool done = status == InkDone;
        notification_message(app->notifications, done ? &sequence_success : &sequence_error);
        message(app, done ? "Badge updated" : "Write interrupted",
                done ? "You can lift the display." : "Check model and position,\nthen try again.");
        show_home(app);
    } else if(status == InkWaiting) {
        status_view(app, "Hold display to back", app->screen->profile->name);
    } else if(status == InkUpdating) {
        status_view(app, "Refreshing display", "Keep the badge in place.");
    } else {
        char label[32];
        snprintf(label, sizeof(label), "Writing %u%%", status - InkWriting);
        status_view(app, label, "Keep the badge in place.");
    }
}

static void write_favorite(InkApp* app) {
    const NfcEinkScreenInfo* profile = nfc_eink_profile(app->favorite.profile);
    if(!profile) return;
    const char* error = NULL;
    app->screen = ink_prepare(profile, app->favorite.path, &error);
    if(!app->screen) {
        message(app, "Cannot write", error);
        return;
    }
    app->page = Status;
    app->last_status = UINT32_MAX;
    ink_start(app->screen, app->nfc);
    tick(app);
}

static bool custom_event(void* context, uint32_t event) {
    InkApp* app = context;
    if(app->page == Profiles && nfc_eink_profile(event)) {
        set_favorite(app, event, "");
    } else if(app->page == Home) {
        if(event == EventWrite) write_favorite(app);
        else if(event == EventChooseProfile) show_profiles(app);
        else if(event == EventChooseImage) choose_image(app);
    }
    return true;
}

static bool back_event(void* context) {
    InkApp* app = context;
    if(app->page == Home) return false;
    if(app->screen) {
        ink_free(app->screen);
        app->screen = NULL;
    }
    show_home(app);
    return true;
}

int32_t dedsec_ink_main(void* arg) {
    UNUSED(arg);
    InkApp* app = calloc(1, sizeof(*app));
    app->gui = furi_record_open(RECORD_GUI);
    app->dialogs = furi_record_open(RECORD_DIALOGS);
    app->notifications = furi_record_open(RECORD_NOTIFICATION);
    Storage* storage = furi_record_open(RECORD_STORAGE);
    storage_simply_mkdir(storage, IMAGE_DIR);
    furi_record_close(RECORD_STORAGE);
    if(!saved_struct_load(FAVORITE_PATH, &app->favorite, sizeof(app->favorite), FAVORITE_MAGIC, 1) ||
       !nfc_eink_profile(app->favorite.profile) ||
       app->favorite.path[sizeof(app->favorite.path) - 1] != '\0') {
        memset(&app->favorite, 0, sizeof(app->favorite));
    }
    app->nfc = nfc_alloc();
    app->menu = submenu_alloc();
    app->widget = widget_alloc();
    app->dispatcher = view_dispatcher_alloc();
    view_dispatcher_set_event_callback_context(app->dispatcher, app);
    view_dispatcher_set_custom_event_callback(app->dispatcher, custom_event);
    view_dispatcher_set_navigation_event_callback(app->dispatcher, back_event);
    view_dispatcher_set_tick_event_callback(app->dispatcher, tick, 100);
    view_dispatcher_add_view(app->dispatcher, 0, submenu_get_view(app->menu));
    view_dispatcher_add_view(app->dispatcher, 1, widget_get_view(app->widget));
    view_dispatcher_attach_to_gui(app->dispatcher, app->gui, ViewDispatcherTypeFullscreen);
    show_home(app);
    view_dispatcher_run(app->dispatcher);
    if(app->screen) ink_free(app->screen);
    view_dispatcher_remove_view(app->dispatcher, 1);
    view_dispatcher_remove_view(app->dispatcher, 0);
    view_dispatcher_free(app->dispatcher);
    widget_free(app->widget);
    submenu_free(app->menu);
    nfc_free(app->nfc);
    furi_record_close(RECORD_NOTIFICATION);
    furi_record_close(RECORD_DIALOGS);
    furi_record_close(RECORD_GUI);
    free(app);
    return 0;
}
