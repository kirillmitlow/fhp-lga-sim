#include <stdlib.h>
#include "lga.h"

// Перемещение частиц (streaming) в соседние узлы гексагональной решётки.
void streaming(Cell **grid_in, Cell **grid_out, int width, int height) {
    // Очищаем выходную решётку перед записью (кроме препятствий)
    for (int y = 0; y < height; y++) {
        for (int x = 0; x < width; x++) {
            if (!grid_out[y][x].is_obstacle) {
                grid_out[y][x].state = 0;
            }
        }
    }

    // Перенос частиц из grid_in в grid_out
    for (int y = 0; y < height; y++) {
        for (int x = 0; x < width; x++) {
            if (grid_in[y][x].is_obstacle) {
                continue;
            }

            uint8_t state = grid_in[y][x].state;

            for (int dir = 0; dir < 6; dir++) {
                if (state & (1 << dir)) {
                    int row_type = y % 2;
                    int nx = x + dx[row_type][dir];
                    int ny = y + dy[dir];

                    // Верхняя и нижняя границы: отражение (bounce-back)
                    if (ny < 0 || ny >= height) {
                        int reverse_dir = (dir + 3) % 6;
                        grid_out[y][x].state |= (uint8_t)(1 << reverse_dir);
                    }
                    // Левая и правая границы: свободный выход (outflow)
                    else if (nx < 0 || nx >= width) {
                        continue;
                    }
                    // Внутренние клетки и препятствия
                    else if (!grid_out[ny][nx].is_obstacle) {
                        grid_out[ny][nx].state |= (uint8_t)(1 << dir);
                    } else {
                        int reverse_dir = (dir + 3) % 6;
                        grid_out[y][x].state |= (uint8_t)(1 << reverse_dir);
                    }
                }
            }

            // Покоящаяся частица (rest) остаётся на месте
            if (state & 0x40) {
                grid_out[y][x].state |= 0x40;
            }
        }
    }
}

// Генерация частиц на входе (левая граница канала, направления вправо: 0, 1, 5).
void apply_inlet(Cell **grid, int width, int height, double rho_in) {
    (void)width;

    double prob = rho_in / 3.0;
    const int right_dirs[3] = {0, 1, 5};

    for (int y = 0; y < height; y++) {
        if (grid[y][0].is_obstacle) {
            continue;
        }
        for (int i = 0; i < 3; i++) {
            int dir = right_dirs[i];
            double r = (double)rand() / RAND_MAX;
            if (r < prob) {
                grid[y][0].state |= (uint8_t)(1 << dir);
            }
        }
    }
}
