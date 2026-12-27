#include <getopt.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "lga.h"

static void print_usage(const char *prog) {
    printf(
        "fhp-lga-sim — двумерный клеточный газовый автомат (FHP-II LGA)\n\n"
        "Использование:\n"
        "  %s [параметры]\n\n"
        "Параметры (поддерживаются короткие и длинные ключи):\n"
        "  -w, --width <int>         Ширина решётки (по умолчанию: 160)\n"
        "  -h, --height <int>        Высота решётки (по умолчанию: 80)\n"
        "  -i, --iters <int>         Количество итераций (по умолчанию: 400)\n"
        "  -r, --rho_in <float>      Плотность частиц на входе (по умолчанию: 1.5)\n"
        "  -d, --diameter <int>      Диаметр цилиндра в центре канала (по умолчанию: 16)\n"
        "  -s, --seed <uint>         Зерно ГСЧ (по умолчанию: текущее время)\n"
        "  -v, --viz_interval <int>  Интервал сохранения PPM-кадров, 0 = отключить (по умолчанию: 20)\n"
        "  -o, --output <dir>        Директория вывода (по умолчанию: output)\n"
        "      --help                Показать эту справку\n",
        prog
    );
}

static int validate_config(const SimConfig *cfg) {
    if (cfg->width < 4 || cfg->height < 4) {
        fprintf(stderr, "Ошибка: width и height должны быть не меньше 4 (получено %dx%d)\n",
                cfg->width, cfg->height);
        return -1;
    }
    if (cfg->iters < 0) {
        fprintf(stderr, "Ошибка: iters должен быть >= 0 (получено %d)\n", cfg->iters);
        return -1;
    }
    if (cfg->rho_in < 0.0) {
        fprintf(stderr, "Ошибка: rho_in должен быть >= 0 (получено %.4f)\n", cfg->rho_in);
        return -1;
    }
    if (cfg->diameter < 0 || cfg->diameter >= cfg->height - 2) {
        fprintf(stderr, "Ошибка: diameter должен быть в диапазоне [0, %d] для height=%d (получено %d)\n",
                cfg->height - 3, cfg->height, cfg->diameter);
        return -1;
    }
    if (cfg->viz_interval < 0) {
        fprintf(stderr, "Ошибка: viz_interval должен быть >= 0 (получено %d)\n", cfg->viz_interval);
        return -1;
    }
    return 0;
}

int main(int argc, char *argv[]) {
    SimConfig cfg = {
        .width = 160,
        .height = 80,
        .iters = 400,
        .rho_in = 1.5,
        .diameter = 16,
        .seed = (unsigned int)time(NULL),
        .viz_interval = 20,
        .out_dir = "output"
    };

    enum { OPT_HELP = 1000 };
    static const struct option long_options[] = {
        {"width",        required_argument, NULL, 'w'},
        {"height",       required_argument, NULL, 'h'},
        {"iters",        required_argument, NULL, 'i'},
        {"rho_in",       required_argument, NULL, 'r'},
        {"rho",          required_argument, NULL, 'r'},
        {"diameter",     required_argument, NULL, 'd'},
        {"seed",         required_argument, NULL, 's'},
        {"viz_interval", required_argument, NULL, 'v'},
        {"output",       required_argument, NULL, 'o'},
        {"help",         no_argument,       NULL, OPT_HELP},
        {NULL,           0,                 NULL, 0}
    };

    int opt;
    while ((opt = getopt_long(argc, argv, "w:h:i:r:d:s:v:o:", long_options, NULL)) != -1) {
        switch (opt) {
            case 'w': cfg.width = atoi(optarg); break;
            case 'h': cfg.height = atoi(optarg); break;
            case 'i': cfg.iters = atoi(optarg); break;
            case 'r': cfg.rho_in = atof(optarg); break;
            case 'd': cfg.diameter = atoi(optarg); break;
            case 's': cfg.seed = (unsigned int)strtoul(optarg, NULL, 10); break;
            case 'v': cfg.viz_interval = atoi(optarg); break;
            case 'o': cfg.out_dir = optarg; break;
            case OPT_HELP:
                print_usage(argv[0]);
                return 0;
            case '?':
            default:
                print_usage(argv[0]);
                return 1;
        }
    }

    if (validate_config(&cfg) != 0) {
        return 1;
    }

    if (ensure_dir(cfg.out_dir) != 0) {
        return 1;
    }

    srand(cfg.seed);
    init_lut();

    Cell **grid_a = allocate_grid(cfg.width, cfg.height);
    Cell **grid_b = allocate_grid(cfg.width, cfg.height);
    if (!grid_a || !grid_b) {
        fprintf(stderr, "Ошибка выделения памяти для решётки %dx%d\n", cfg.width, cfg.height);
        free_grid(grid_a, cfg.height);
        free_grid(grid_b, cfg.height);
        return 1;
    }

    init_obstacles(grid_a, cfg.width, cfg.height, cfg.diameter);
    init_obstacles(grid_b, cfg.width, cfg.height, cfg.diameter);
    init_particles(grid_a, cfg.width, cfg.height, cfg.rho_in);

    printf("fhp-lga-sim: %dx%d, iters=%d, rho_in=%.3f, diameter=%d, seed=%u, viz_interval=%d, out=%s\n",
           cfg.width, cfg.height, cfg.iters, cfg.rho_in, cfg.diameter, cfg.seed, cfg.viz_interval, cfg.out_dir);

    int frames_saved = 0;
    int last_saved_step = -1;

    if (cfg.viz_interval > 0) {
        if (save_ppm(grid_a, cfg.width, cfg.height, frames_saved, cfg.out_dir) != 0) {
            free_grid(grid_a, cfg.height);
            free_grid(grid_b, cfg.height);
            return 1;
        }
        frames_saved++;
        last_saved_step = 0;
    }

    // Главный цикл симуляции (ping-pong буферизация)
    for (int i = 0; i < cfg.iters; i++) {
        streaming(grid_a, grid_b, cfg.width, cfg.height);
        apply_inlet(grid_b, cfg.width, cfg.height, cfg.rho_in);
        collision(grid_b, cfg.width, cfg.height);

        Cell **temp = grid_b;
        grid_b = grid_a;
        grid_a = temp;

        int step = i + 1;
        if (cfg.viz_interval > 0 && (step % cfg.viz_interval == 0)) {
            if (save_ppm(grid_a, cfg.width, cfg.height, frames_saved, cfg.out_dir) != 0) {
                free_grid(grid_a, cfg.height);
                free_grid(grid_b, cfg.height);
                return 1;
            }
            frames_saved++;
            last_saved_step = step;
        }
    }

    // Гарантируем сохранение финального кадра, если визуализация включена
    if (cfg.viz_interval > 0 && last_saved_step != cfg.iters) {
        if (save_ppm(grid_a, cfg.width, cfg.height, frames_saved, cfg.out_dir) != 0) {
            free_grid(grid_a, cfg.height);
            free_grid(grid_b, cfg.height);
            return 1;
        }
        frames_saved++;
    }

    long total_particles = 0;
    long free_cells = 0;
    long obstacle_cells = 0;

    for (int y = 0; y < cfg.height; y++) {
        for (int x = 0; x < cfg.width; x++) {
            if (grid_a[y][x].is_obstacle) {
                obstacle_cells++;
            } else {
                free_cells++;
                total_particles += count_particles(grid_a[y][x].state);
            }
        }
    }

    double avg_rho = (free_cells > 0) ? ((double)total_particles / (double)free_cells) : 0.0;

    printf("Симуляция завершена. Кадров PPM: %d, средняя плотность: %.6f\n", frames_saved, avg_rho);

    int rc = 0;
    if (save_txt(&cfg, avg_rho, total_particles, free_cells, obstacle_cells) != 0) {
        rc = 1;
    }
    if (save_bin(grid_a, cfg.width, cfg.height, cfg.out_dir) != 0) {
        rc = 1;
    }

    free_grid(grid_a, cfg.height);
    free_grid(grid_b, cfg.height);
    return rc;
}
