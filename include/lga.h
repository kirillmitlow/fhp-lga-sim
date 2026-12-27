#ifndef LGA_H
#define LGA_H

#include <stdbool.h>
#include <stdint.h>

// Структура клетки решётки
typedef struct {
    uint8_t state;    // Битовая маска частиц (6 направлений + 1 rest-частица)
    bool is_obstacle; // Флаг препятствия
} Cell;

// Конфигурация запуска симуляции
typedef struct {
    int width;
    int height;
    int iters;
    double rho_in;
    int diameter;
    unsigned int seed;
    int viz_interval;
    const char *out_dir;
} SimConfig;

// Массивы смещений для гексагональной сетки (even / odd строки)
extern int dy[6];
extern int dx[2][6];

// Таблицы поиска для двух хиральных состояний правил FHP-II
extern uint8_t lut_a[128];
extern uint8_t lut_b[128];

// Функции инициализации и управления памятью
void init_lut(void);
Cell **allocate_grid(int width, int height);
void free_grid(Cell **grid, int height);
void init_obstacles(Cell **grid, int width, int height, int diameter);
void init_particles(Cell **grid, int width, int height, double rho);

// Основные этапы эволюции автомата
void collision(Cell **grid, int width, int height);
void streaming(Cell **grid_in, Cell **grid_out, int width, int height);
void apply_inlet(Cell **grid, int width, int height, double rho_in);

// Функции вывода и сохранения результатов
int count_particles(uint8_t state);
void print_grid_to_console(Cell **grid, int width, int height);
int ensure_dir(const char *path);
int save_ppm(Cell **grid, int width, int height, int frame, const char *out_dir);
int save_bin(Cell **grid, int width, int height, const char *out_dir);
int save_txt(const SimConfig *cfg, double avg_rho, long total_particles, long free_cells, long obstacle_cells);

#endif
