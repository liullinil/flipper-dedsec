#pragma once

#include <stdbool.h>
#include <stdint.h>

#define GRID_LEVELS 3
#define GRID_WIDTH 6
#define GRID_HEIGHT 4

enum { GridNorth = 1, GridEast = 2, GridSouth = 4, GridWest = 8 };

typedef struct {
    uint8_t level, width, height, inlet, outlet;
    uint8_t x, y;
    uint16_t turns;
    bool online;
    uint8_t trace[GRID_HEIGHT][GRID_WIDTH];
    bool powered[GRID_HEIGHT][GRID_WIDTH];
} GridBoard;

void grid_board_start(GridBoard* board, uint8_t level);
void grid_board_move(GridBoard* board, int dx, int dy);
void grid_board_rotate(GridBoard* board);
