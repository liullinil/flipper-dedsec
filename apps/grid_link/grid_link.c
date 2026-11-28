#include "grid_board.h"

#include <furi.h>
#include <gui/gui.h>
#include <gui/view_port.h>
#include <input/input.h>

#define TILE 12

typedef struct {
    GridBoard board;
    FuriMutex* lock;
    FuriMessageQueue* events;
} GridGame;

static void draw_tile(Canvas* canvas, int x, int y, uint8_t pins, bool live, bool cursor) {
    int mid_x = x + 5, mid_y = y + 5;
    if(pins & GridNorth) canvas_draw_box(canvas, mid_x, y, live ? 2 : 1, 6);
    if(pins & GridEast) canvas_draw_box(canvas, mid_x, mid_y, 7, live ? 2 : 1);
    if(pins & GridSouth) canvas_draw_box(canvas, mid_x, mid_y, live ? 2 : 1, 7);
    if(pins & GridWest) canvas_draw_box(canvas, x, mid_y, 6, live ? 2 : 1);
    if(live) canvas_draw_box(canvas, mid_x - 1, mid_y - 1, 4, 4);
    else canvas_draw_frame(canvas, mid_x - 1, mid_y - 1, 3, 3);
    if(cursor) {
        for(int i = 0; i < 2; ++i) {
            int top = y + i * (TILE - 1);
            canvas_draw_line(canvas, x, top, x + 3, top);
            canvas_draw_line(canvas, x + 8, top, x + 11, top);
            canvas_draw_dot(canvas, x, top + (i ? -1 : 1));
            canvas_draw_dot(canvas, x + 11, top + (i ? -1 : 1));
        }
    } else {
        canvas_draw_dot(canvas, x, y);
    }
}

static void draw(Canvas* canvas, void* context) {
    GridGame* game = context;
    furi_mutex_acquire(game->lock, FuriWaitForever);
    const GridBoard* b = &game->board;
    char text[24];
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_box(canvas, 0, 0, 128, 12);
    canvas_set_color(canvas, ColorWhite);
    canvas_draw_str(canvas, 2, 10, "GRID LINK");
    canvas_set_font(canvas, FontSecondary);
    snprintf(text, sizeof(text), "SECTOR 0%u/03", b->level + 1);
    canvas_draw_str_aligned(canvas, 125, 9, AlignRight, AlignBottom, text);
    canvas_set_color(canvas, ColorBlack);
    int left = 8 + (GRID_WIDTH - b->width) * TILE / 2;
    int top = 14 + (GRID_HEIGHT - b->height) * TILE / 2;
    for(unsigned y = 0; y < b->height; ++y) {
        for(unsigned x = 0; x < b->width; ++x) {
            draw_tile(canvas, left + x * TILE, top + y * TILE, b->trace[y][x],
                      b->powered[y][x], b->x == x && b->y == y);
        }
    }
    int inlet_y = top + b->inlet * TILE + 5;
    for(int i = 0; i < 4; ++i) {
        canvas_draw_line(canvas, left - 6 + i, inlet_y - 3 + i,
                         left - 6 + i, inlet_y + 3 - i);
    }
    int outlet_x = left + b->width * TILE, outlet_y = top + b->outlet * TILE + 5;
    canvas_draw_line(canvas, outlet_x, outlet_y, outlet_x + 4, outlet_y);
    canvas_draw_frame(canvas, outlet_x + 3, outlet_y - 2, 5, 5);
    canvas_draw_line(canvas, 90, 14, 90, 62);
    canvas_draw_str(canvas, 94, 23, "Turns");
    snprintf(text, sizeof(text), "%u", b->turns);
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_str(canvas, 94, 37, text);
    canvas_set_font(canvas, FontSecondary);
    canvas_draw_str(canvas, 94, 50, "OK");
    canvas_draw_str(canvas, 94, 60, "rotate");
    if(b->online) {
        canvas_set_color(canvas, ColorWhite);
        canvas_draw_box(canvas, 11, 16, 106, 42);
        canvas_set_color(canvas, ColorBlack);
        canvas_draw_frame(canvas, 11, 16, 106, 42);
        canvas_set_font(canvas, FontPrimary);
        canvas_draw_str_aligned(canvas, 64, 31, AlignCenter, AlignBottom,
                                b->level + 1 == GRID_LEVELS ? "Grid online" : "Link online");
        canvas_set_font(canvas, FontSecondary);
        snprintf(text, sizeof(text), "%u turns", b->turns);
        canvas_draw_str_aligned(canvas, 64, 42, AlignCenter, AlignBottom, text);
        canvas_draw_str_aligned(canvas, 64, 53, AlignCenter, AlignBottom,
                                b->level + 1 == GRID_LEVELS ? "OK: play again" : "OK: next sector");
    }
    furi_mutex_release(game->lock);
}

static void input(InputEvent* event, void* context) {
    GridGame* game = context;
    if(event->type == InputTypeShort || (event->type == InputTypeRepeat && event->key < InputKeyOk))
        furi_message_queue_put(game->events, &event->key, 0);
}

int32_t grid_link_app(void* context) {
    UNUSED(context);
    GridGame* game = malloc(sizeof(GridGame));
    game->lock = furi_mutex_alloc(FuriMutexTypeNormal);
    game->events = furi_message_queue_alloc(8, sizeof(InputKey));
    grid_board_start(&game->board, 0);
    ViewPort* view = view_port_alloc();
    view_port_draw_callback_set(view, draw, game);
    view_port_input_callback_set(view, input, game);
    Gui* gui = furi_record_open(RECORD_GUI);
    gui_add_view_port(gui, view, GuiLayerFullscreen);
    for(;;) {
        InputKey key;
        if(furi_message_queue_get(game->events, &key, FuriWaitForever) != FuriStatusOk) continue;
        if(key == InputKeyBack) break;
        furi_mutex_acquire(game->lock, FuriWaitForever);
        GridBoard* board = &game->board;
        if(board->online) {
            if(key == InputKeyOk) grid_board_start(board, (board->level + 1) % GRID_LEVELS);
        } else {
            switch(key) {
            case InputKeyLeft: grid_board_move(board, -1, 0); break;
            case InputKeyRight: grid_board_move(board, 1, 0); break;
            case InputKeyUp: grid_board_move(board, 0, -1); break;
            case InputKeyDown: grid_board_move(board, 0, 1); break;
            case InputKeyOk: grid_board_rotate(board); break;
            default: break;
            }
        }
        furi_mutex_release(game->lock);
        view_port_update(view);
    }
    gui_remove_view_port(gui, view);
    view_port_free(view);
    furi_record_close(RECORD_GUI);
    furi_message_queue_free(game->events);
    furi_mutex_free(game->lock);
    free(game);
    return 0;
}
