#include <stdlib.h>
#include "lga.h"

// Выполняет этап столкновения (collision) для всех свободных клеток решётки.
void collision(Cell **grid, int width, int height) {
    for (int y = 0; y < height; y++) {
        for (int x = 0; x < width; x++) {
            if (grid[y][x].is_obstacle) {
                continue;
            }

            uint8_t s = grid[y][x].state & 0x7F;

            // Случайный равновероятный выбор хиральной таблицы обеспечивает
            // изотропию макроскопического потока при 2-частичных лобовых столкновениях.
            if (rand() % 2 == 0) {
                grid[y][x].state = lut_a[s];
            } else {
                grid[y][x].state = lut_b[s];
            }
        }
    }
}
