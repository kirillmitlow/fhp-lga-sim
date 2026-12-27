#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

#ifdef _WIN32
#include <direct.h>
#define MKDIR(path) _mkdir(path)
#else
#include <sys/types.h>
#define MKDIR(path) mkdir(path, 0755)
#endif

#include "lga.h"

// Подсчёт количества частиц в клетке по битовой маске (6 движущихся + 1 rest).
int count_particles(uint8_t state) {
    int count = 0;
    for (int i = 0; i < 7; i++) {
        if (state & (1 << i)) {
            count++;
        }
    }
    return count;
}

// Рекурсивное создание директории (аналог mkdir -p).
int ensure_dir(const char *path) {
    if (!path || path[0] == '\0') {
        return -1;
    }

    char buf[512];
    size_t len = strlen(path);
    if (len >= sizeof(buf)) {
        fprintf(stderr, "Ошибка: слишком длинный путь '%s'\n", path);
        return -1;
    }

    memcpy(buf, path, len + 1);
    while (len > 1 && (buf[len - 1] == '/' || buf[len - 1] == '\\')) {
        buf[--len] = '\0';
    }

    for (char *p = buf + 1; *p != '\0'; p++) {
        if (*p == '/' || *p == '\\') {
            char sep = *p;
            *p = '\0';
            if (MKDIR(buf) != 0 && errno != EEXIST) {
                fprintf(stderr, "Ошибка создания директории '%s': %s\n", buf, strerror(errno));
                return -1;
            }
            *p = sep;
        }
    }

    if (MKDIR(buf) != 0 && errno != EEXIST) {
        fprintf(stderr, "Ошибка создания директории '%s': %s\n", buf, strerror(errno));
        return -1;
    }
    return 0;
}

// Вывод решётки в терминал с использованием ANSI-цветов.
void print_grid_to_console(Cell **grid, int width, int height) {
    for (int y = 0; y < height; y++) {
        if (y % 2 != 0) {
            printf(" ");
        }
        for (int x = 0; x < width; x++) {
            if (grid[y][x].is_obstacle) {
                printf("\033[34m# \033[0m");
            } else if (grid[y][x].state == 0) {
                printf("  ");
            } else {
                printf("\033[31m* \033[0m");
            }
        }
        printf("\n");
    }
}

// Сохранение текущего кадра в текстовый графический формат PPM (P3).
int save_ppm(Cell **grid, int width, int height, int frame, const char *out_dir) {
    char filename[512];
    int n = snprintf(filename, sizeof(filename), "%s/frame_%04d.ppm", out_dir, frame);
    if (n < 0 || (size_t)n >= sizeof(filename)) {
        fprintf(stderr, "Ошибка: слишком длинный путь к файлу кадра\n");
        return -1;
    }

    FILE *f = fopen(filename, "w");
    if (!f) {
        fprintf(stderr, "Ошибка открытия файла '%s': %s\n", filename, strerror(errno));
        return -1;
    }

    fprintf(f, "P3\n%d %d\n255\n", width, height);

    for (int y = 0; y < height; y++) {
        for (int x = 0; x < width; x++) {
            if (grid[y][x].is_obstacle) {
                fprintf(f, "20 24 30 ");
            } else {
                int p_count = count_particles(grid[y][x].state);
                if (p_count == 0) {
                    fprintf(f, "248 250 252 ");
                } else {
                    int r = 248 - p_count * 35;
                    int g = 248 - p_count * 26;
                    if (r < 12) r = 12;
                    if (g < 52) g = 52;
                    fprintf(f, "%d %d 235 ", r, g);
                }
            }
        }
        fprintf(f, "\n");
    }

    if (fclose(f) != 0) {
        fprintf(stderr, "Ошибка закрытия файла '%s': %s\n", filename, strerror(errno));
        return -1;
    }
    return 0;
}

// Сохранение итогового состояния решётки в бинарный файл grid.bin.
int save_bin(Cell **grid, int width, int height, const char *out_dir) {
    char filename[512];
    int n = snprintf(filename, sizeof(filename), "%s/grid.bin", out_dir);
    if (n < 0 || (size_t)n >= sizeof(filename)) {
        fprintf(stderr, "Ошибка: слишком длинный путь к grid.bin\n");
        return -1;
    }

    FILE *f_bin = fopen(filename, "wb");
    if (!f_bin) {
        fprintf(stderr, "Ошибка открытия файла '%s': %s\n", filename, strerror(errno));
        return -1;
    }

    for (int y = 0; y < height; y++) {
        if (fwrite(grid[y], sizeof(Cell), (size_t)width, f_bin) != (size_t)width) {
            fprintf(stderr, "Ошибка записи в '%s'\n", filename);
            fclose(f_bin);
            return -1;
        }
    }

    if (fclose(f_bin) != 0) {
        fprintf(stderr, "Ошибка закрытия файла '%s': %s\n", filename, strerror(errno));
        return -1;
    }

    printf("Состояние сохранено в %s\n", filename);
    return 0;
}

// Сохранение параметров запуска и итоговой плотности в result.txt.
int save_txt(const SimConfig *cfg, double avg_rho, long total_particles, long free_cells, long obstacle_cells) {
    char filename[512];
    int n = snprintf(filename, sizeof(filename), "%s/result.txt", cfg->out_dir);
    if (n < 0 || (size_t)n >= sizeof(filename)) {
        fprintf(stderr, "Ошибка: слишком длинный путь к result.txt\n");
        return -1;
    }

    FILE *f_out = fopen(filename, "w");
    if (!f_out) {
        fprintf(stderr, "Ошибка открытия файла '%s': %s\n", filename, strerror(errno));
        return -1;
    }

    fprintf(f_out, "width=%d\n", cfg->width);
    fprintf(f_out, "height=%d\n", cfg->height);
    fprintf(f_out, "iters=%d\n", cfg->iters);
    fprintf(f_out, "rho_in=%.6f\n", cfg->rho_in);
    fprintf(f_out, "diameter=%d\n", cfg->diameter);
    fprintf(f_out, "seed=%u\n", cfg->seed);
    fprintf(f_out, "viz_interval=%d\n", cfg->viz_interval);
    fprintf(f_out, "cell_size=%zu\n", sizeof(Cell));
    fprintf(f_out, "free_cells=%ld\n", free_cells);
    fprintf(f_out, "obstacle_cells=%ld\n", obstacle_cells);
    fprintf(f_out, "total_particles=%ld\n", total_particles);
    fprintf(f_out, "avg_rho=%.6f\n", avg_rho);

    if (fclose(f_out) != 0) {
        fprintf(stderr, "Ошибка закрытия файла '%s': %s\n", filename, strerror(errno));
        return -1;
    }

    printf("Итоговая статистика сохранена в %s\n", filename);
    return 0;
}
