#include "amiibo_store.h"

#include <dialogs/dialogs.h>
#include <furi.h>
#include <gui/gui.h>
#include <gui/modules/loading.h>
#include <gui/modules/submenu.h>
#include <gui/modules/text_input.h>
#include <gui/modules/widget.h>
#include <gui/view_dispatcher.h>
#include <loader/loader.h>
#include <stdlib.h>
#include <string.h>

#define FIGURE_DIR EXT_PATH("nfc")
#define QUERY_SIZE 48

typedef enum {
    Home,
    Search,
    Results,
    Card,
    Games
} Screen;
typedef enum {
    MenuView,
    SearchView,
    CardView,
    LoadingView
} ViewId;
typedef enum {
    SearchCatalog,
    BrowseCatalog,
    SavedFigures,
    ReadFigure,
    SubmitSearch,
    NextPage,
    PreviousPage,
    LinkFile,
    EmulateFile,
    ShowGames,
    FirstFigure,
} Action;

typedef struct {
    Storage* storage;
    DialogsApp* dialogs;
    ViewDispatcher* dispatcher;
    Submenu* menu;
    TextInput* keyboard;
    Widget* card;
    Loading* loading;
    Screen screen;
    Screen search_from;
    Screen card_from;
    char query[QUERY_SIZE];
    char draft[QUERY_SIZE];
    AmiiboPage matches;
    size_t offset;
    size_t selected;
    FuriString* file_path;
    bool linked;
} LibraryApp;

static void menu_click(void* context, uint32_t action) {
    LibraryApp* app = context;
    view_dispatcher_send_custom_event(app->dispatcher, action);
}

static void search_submit(void* context) {
    menu_click(context, SubmitSearch);
}

static void card_click(GuiButtonType button, InputType type, void* context) {
    if(type != InputTypeShort) return;
    LibraryApp* app = context;
    uint32_t action = LinkFile;
    if(button == GuiButtonTypeLeft)
        action = ShowGames;
    else if(button == GuiButtonTypeCenter && app->linked)
        action = EmulateFile;
    menu_click(app, action);
}

static void notice(LibraryApp* app, const char* title, const char* body) {
    DialogMessage* message = dialog_message_alloc();
    dialog_message_set_header(message, title, 64, 3, AlignCenter, AlignTop);
    dialog_message_set_text(message, body, 64, 32, AlignCenter, AlignCenter);
    dialog_message_set_buttons(message, NULL, "OK", NULL);
    dialog_message_show(app->dialogs, message);
    dialog_message_free(message);
}

static void add_item(LibraryApp* app, const char* label, uint32_t action) {
    submenu_add_item(app->menu, label, action, menu_click, app);
}

static void show_home(LibraryApp* app) {
    app->screen = Home;
    submenu_reset(app->menu);
    submenu_set_header(app->menu, "Amiibo Library");
    add_item(app, "Search catalog", SearchCatalog);
    add_item(app, "Browse catalog", BrowseCatalog);
    add_item(app, "My NFC files", SavedFigures);
    add_item(app, "Read a figure in NFC", ReadFigure);
    view_dispatcher_switch_to_view(app->dispatcher, MenuView);
}

static void show_keyboard(LibraryApp* app) {
    app->search_from = app->screen;
    app->screen = Search;
    strlcpy(app->draft, app->query, sizeof(app->draft));
    text_input_reset(app->keyboard);
    text_input_set_header_text(app->keyboard, "Name, game, series or ID");
    text_input_set_result_callback(
        app->keyboard, search_submit, app, app->draft, sizeof(app->draft), false);
    text_input_set_minimum_length(app->keyboard, 0);
    view_dispatcher_switch_to_view(app->dispatcher, SearchView);
}

static void show_results(LibraryApp* app) {
    app->screen = Results;
    submenu_reset(app->menu);
    if(app->matches.count == 0) {
        submenu_set_header(app->menu, "No matching entries");
        add_item(app, "Edit search", SearchCatalog);
        add_item(app, "Browse all", BrowseCatalog);
    } else {
        FuriString* label = furi_string_alloc_printf(
            "%u-%u / %u",
            (unsigned)app->offset + 1,
            (unsigned)(app->offset + app->matches.count),
            (unsigned)app->matches.total);
        if(app->query[0]) furi_string_cat_printf(label, "  %s", app->query);
        submenu_set_header(app->menu, furi_string_get_cstr(label));
        for(size_t i = 0; i < app->matches.count; i++) {
            const AmiiboEntry* entry = &app->matches.entries[i];
            furi_string_printf(label, "%s / %s", entry->name, entry->amiibo_series);
            add_item(app, furi_string_get_cstr(label), FirstFigure + i);
        }
        furi_string_free(label);
        if(app->offset + app->matches.count < app->matches.total)
            add_item(app, "Next page", NextPage);
        if(app->offset > 0) add_item(app, "Previous page", PreviousPage);
        add_item(app, "Edit search", SearchCatalog);
        submenu_set_selected_item(app->menu, FirstFigure + app->selected);
    }
    view_dispatcher_switch_to_view(app->dispatcher, MenuView);
}

static void find_page(LibraryApp* app, size_t index) {
    view_dispatcher_switch_to_view(app->dispatcher, LoadingView);
    app->offset = index / AMIIBO_PAGE_SIZE * AMIIBO_PAGE_SIZE;
    if(!amiibo_search(app->storage, app->query, app->offset, &app->matches)) {
        notice(app, "Catalog unavailable", "Reinstall the library\nand its SD resources.");
        show_home(app);
        return;
    }
    if(app->offset && !app->matches.count) {
        /* A bookmarked page may disappear after a catalog update. */
        find_page(app, 0);
        return;
    }
    app->selected = index - app->offset;
    if(app->selected >= app->matches.count) app->selected = 0;
    show_results(app);
}

static void show_card(LibraryApp* app) {
    const AmiiboEntry* entry = &app->matches.entries[app->selected];
    app->screen = Card;
    app->linked = amiibo_linked_path(app->storage, entry->id, app->file_path);
    FuriString* text = furi_string_alloc_printf(
        "\e#%s\n%s / %s\nGame series: %s\nModel ID: %s",
        entry->name,
        entry->type,
        entry->amiibo_series,
        entry->game_series,
        entry->id);
    if(app->linked) {
        const char* name = strrchr(furi_string_get_cstr(app->file_path), '/');
        if(name) furi_string_cat_printf(text, "\nFile: %s", name + 1);
    } else {
        furi_string_cat_str(text, "\nLink a saved .nfc file to emulate.");
    }
    widget_reset(app->card);
    widget_add_text_scroll_element(app->card, 2, 1, 120, 48, furi_string_get_cstr(text));
    furi_string_free(text);
    widget_add_button_element(
        app->card, GuiButtonTypeCenter, app->linked ? "Emulate" : "Link .nfc", card_click, app);
    if(entry->game_ids[0])
        widget_add_button_element(app->card, GuiButtonTypeLeft, "Games", card_click, app);
    if(app->linked)
        widget_add_button_element(app->card, GuiButtonTypeRight, "File", card_click, app);
    view_dispatcher_switch_to_view(app->dispatcher, CardView);
}

static void show_games(LibraryApp* app) {
    FuriString* titles = furi_string_alloc();
    if(amiibo_games(app->storage, &app->matches.entries[app->selected], titles)) {
        widget_reset(app->card);
        widget_add_string_element(
            app->card, 2, 0, AlignLeft, AlignTop, FontPrimary, "Compatible games");
        widget_add_text_scroll_element(app->card, 2, 14, 120, 49, furi_string_get_cstr(titles));
        app->screen = Games;
    } else {
        notice(app, "Games unavailable", "Check the library's\nSD resources.");
    }
    furi_string_free(titles);
}

static bool pick_file(LibraryApp* app, FuriString* path) {
    DialogsFileBrowserOptions opts;
    dialog_file_browser_set_basic_options(&opts, ".nfc", NULL);
    opts.base_path = FIGURE_DIR;
    FuriString* start = furi_string_alloc_set(FIGURE_DIR);
    bool picked = dialog_file_browser_show(app->dialogs, path, start, &opts);
    furi_string_free(start);
    return picked;
}

static void open_nfc(LibraryApp* app, const char* path) {
    Loader* loader = furi_record_open(RECORD_LOADER);
    FuriString* self = furi_string_alloc();
    bool reopen = loader_get_application_launch_path(loader, self);
    loader_enqueue_launch(loader, "NFC", path, LoaderDeferredLaunchFlagGui);
    if(reopen) {
        FuriString* resume = furi_string_alloc();
        if(app->screen == Card && app->card_from == Results)
            furi_string_printf(
                resume, "%u|%s", (unsigned)(app->offset + app->selected), app->query);
        loader_enqueue_launch(
            loader,
            furi_string_get_cstr(self),
            furi_string_empty(resume) ? NULL : furi_string_get_cstr(resume),
            LoaderDeferredLaunchFlagGui);
        furi_string_free(resume);
    }
    furi_string_free(self);
    furi_record_close(RECORD_LOADER);
    view_dispatcher_stop(app->dispatcher);
}

static void link_and_show(LibraryApp* app, const char* path) {
    AmiiboLinkResult result =
        amiibo_link_file(app->storage, app->matches.entries[app->selected].id, path);
    if(result == AmiiboLinkWrongFigure) {
        notice(app, "Different figure", "The model ID in this file\ndoes not match this entry.");
    } else if(result == AmiiboLinkInvalidFile) {
        notice(app, "Unreadable figure", "Choose a complete\nNTAG215 .nfc save.");
    } else if(result == AmiiboLinkStorageError) {
        notice(app, "Could not link file", "Check the SD card.");
    }
    show_card(app);
}

static void open_file_picker(LibraryApp* app) {
    FuriString* path = furi_string_alloc();
    if(pick_file(app, path)) {
        const char* selected = furi_string_get_cstr(path);
        if(app->screen == Card) {
            link_and_show(app, selected);
        } else {
            char id[17];
            view_dispatcher_switch_to_view(app->dispatcher, LoadingView);
            if(!amiibo_file_id(app->storage, selected, id)) {
                notice(app, "Unreadable figure", "Choose a complete\nNTAG215 .nfc save.");
                show_home(app);
            } else if(
                amiibo_search(app->storage, id, 0, &app->matches) && app->matches.count &&
                strcmp(app->matches.entries[0].id, id) == 0) {
                app->selected = 0;
                app->card_from = Home;
                link_and_show(app, selected);
            } else {
                /* New figures and personal files still open without catalog metadata. */
                open_nfc(app, selected);
            }
        }
    }
    furi_string_free(path);
}

static void emulate(LibraryApp* app) {
    char id[17];
    const char* path = furi_string_get_cstr(app->file_path);
    if(amiibo_file_id(app->storage, path, id) &&
       strcmp(app->matches.entries[app->selected].id, id) == 0) {
        open_nfc(app, path);
    } else {
        notice(app, "File moved or changed", "Choose the saved file\nfor this figure again.");
        open_file_picker(app);
        if(app->screen == Card) show_card(app);
    }
}

static bool on_action(void* context, uint32_t action) {
    LibraryApp* app = context;
    if(app->screen == Results && action >= FirstFigure &&
       action - FirstFigure < app->matches.count) {
        app->selected = action - FirstFigure;
        app->card_from = Results;
        show_card(app);
        return true;
    }
    switch(action) {
    case SearchCatalog:
        show_keyboard(app);
        break;
    case BrowseCatalog:
        app->query[0] = '\0';
        find_page(app, 0);
        break;
    case SubmitSearch:
        strlcpy(app->query, app->draft, sizeof(app->query));
        find_page(app, 0);
        break;
    case NextPage:
        find_page(app, app->offset + app->matches.count);
        break;
    case PreviousPage:
        if(app->offset >= AMIIBO_PAGE_SIZE) find_page(app, app->offset - AMIIBO_PAGE_SIZE);
        break;
    case LinkFile:
    case SavedFigures:
        open_file_picker(app);
        break;
    case EmulateFile:
        if(app->screen == Card && app->linked) emulate(app);
        break;
    case ShowGames:
        if(app->screen == Card) show_games(app);
        break;
    case ReadFigure:
        open_nfc(app, NULL);
        break;
    default:
        return false;
    }
    return true;
}

static bool on_back(void* context) {
    LibraryApp* app = context;
    if(app->screen == Home) return false;
    if(app->screen == Games)
        show_card(app);
    else if(
        (app->screen == Search && app->search_from == Results) ||
        (app->screen == Card && app->card_from == Results))
        show_results(app);
    else
        show_home(app);
    return true;
}

int32_t amiibo_library_main(void* arg) {
    LibraryApp* app = calloc(1, sizeof(*app));
    Gui* gui = furi_record_open(RECORD_GUI);
    app->storage = furi_record_open(RECORD_STORAGE);
    app->dialogs = furi_record_open(RECORD_DIALOGS);
    app->file_path = furi_string_alloc();
    app->menu = submenu_alloc();
    app->keyboard = text_input_alloc();
    app->card = widget_alloc();
    app->loading = loading_alloc();
    app->dispatcher = view_dispatcher_alloc();
    view_dispatcher_set_event_callback_context(app->dispatcher, app);
    view_dispatcher_set_custom_event_callback(app->dispatcher, on_action);
    view_dispatcher_set_navigation_event_callback(app->dispatcher, on_back);
    view_dispatcher_add_view(app->dispatcher, MenuView, submenu_get_view(app->menu));
    view_dispatcher_add_view(app->dispatcher, SearchView, text_input_get_view(app->keyboard));
    view_dispatcher_add_view(app->dispatcher, CardView, widget_get_view(app->card));
    view_dispatcher_add_view(app->dispatcher, LoadingView, loading_get_view(app->loading));
    view_dispatcher_attach_to_gui(app->dispatcher, gui, ViewDispatcherTypeFullscreen);
    const char* args = arg;
    char* next = NULL;
    unsigned long index = args ? strtoul(args, &next, 10) : 0;
    if(next && next != args && *next == '|' && index <= UINT16_MAX) {
        strlcpy(app->query, next + 1, sizeof(app->query));
        find_page(app, index);
    } else {
        show_home(app);
    }
    view_dispatcher_run(app->dispatcher);
    view_dispatcher_remove_view(app->dispatcher, LoadingView);
    view_dispatcher_remove_view(app->dispatcher, CardView);
    view_dispatcher_remove_view(app->dispatcher, SearchView);
    view_dispatcher_remove_view(app->dispatcher, MenuView);
    view_dispatcher_free(app->dispatcher);
    loading_free(app->loading);
    widget_free(app->card);
    text_input_free(app->keyboard);
    submenu_free(app->menu);
    furi_string_free(app->file_path);
    furi_record_close(RECORD_DIALOGS);
    furi_record_close(RECORD_STORAGE);
    furi_record_close(RECORD_GUI);
    free(app);
    return 0;
}
