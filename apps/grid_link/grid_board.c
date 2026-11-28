#include "grid_board.h"

#include <string.h>

typedef struct {
    uint8_t width, height, inlet;
    const char* route;
} Sector;

/* The last move of each route exits to the right. Every tile has two pins. */
static const Sector sectors[GRID_LEVELS] = {
    {4, 3, 0, "RDRRUR"},
    {5, 3, 2, "RURURDRDR"},
    {6, 4, 1, "RURRDLDRDRUURDR"},
};

static uint8_t rotate(uint8_t pins) {
    return ((pins << 1) & 15) | (pins >> 3);
}

static uint8_t opposite(uint8_t pin) {
    return rotate(rotate(pin));
}

static void step(int* x, int* y, uint8_t direction) {
    if(direction == GridEast) ++*x;
    else if(direction == GridWest) --*x;
    else if(direction == GridNorth) --*y;
    else ++*y;
}

static void update_power(GridBoard* board) {
    memset(board->powered, 0, sizeof(board->powered));
    board->online = false;
    int x = 0, y = board->inlet;
    uint8_t incoming = GridWest;
    while(x >= 0 && x < board->width && y >= 0 && y < board->height) {
        uint8_t pins = board->trace[y][x];
        if(!(pins & incoming) || board->powered[y][x]) break;
        board->powered[y][x] = true;
        uint8_t outgoing = pins ^ incoming;
        step(&x, &y, outgoing);
        incoming = opposite(outgoing);
    }
    board->online = x == board->width && y == board->outlet;
}

void grid_board_start(GridBoard* board, uint8_t level) {
    memset(board, 0, sizeof(*board));
    const Sector* sector = &sectors[level];
    board->level = level;
    board->width = sector->width;
    board->height = sector->height;
    board->y = board->inlet = sector->inlet;
    int x = 0, y = board->inlet;
    uint8_t incoming = GridWest;
    for(const char* route = sector->route; *route; ++route) {
        uint8_t outgoing = GridEast;
        if(*route == 'U') outgoing = GridNorth;
        else if(*route == 'D') outgoing = GridSouth;
        else if(*route == 'L') outgoing = GridWest;
        board->trace[y][x] = incoming | outgoing;
        step(&x, &y, outgoing);
        incoming = opposite(outgoing);
    }
    board->outlet = y;
    /* Deterministic shuffle gives each sector a distinct, repeatable puzzle. */
    uint32_t random = 23 + level;
    for(y = 0; y < board->height; ++y) {
        for(x = 0; x < board->width; ++x) {
            random = random * 1664525U + 1013904223U;
            uint8_t pins = board->trace[y][x];
            if(!pins) pins = (random & 0x80) ? GridWest | GridEast : GridNorth | GridEast;
            unsigned turns = random >> 30;
            while(turns--) pins = rotate(pins);
            board->trace[y][x] = pins;
        }
    }
    while(board->trace[board->inlet][0] & GridWest) {
        board->trace[board->inlet][0] = rotate(board->trace[board->inlet][0]);
    }
    update_power(board);
}

void grid_board_move(GridBoard* board, int dx, int dy) {
    int x = board->x + dx, y = board->y + dy;
    if(x >= 0 && x < board->width && y >= 0 && y < board->height) {
        board->x = x;
        board->y = y;
    }
}

void grid_board_rotate(GridBoard* board) {
    uint8_t* tile = &board->trace[board->y][board->x];
    *tile = rotate(*tile);
    if(board->turns < UINT16_MAX) ++board->turns;
    update_power(board);
}
