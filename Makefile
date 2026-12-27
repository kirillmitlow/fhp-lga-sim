CC := gcc
CFLAGS := -Wall -Wextra -Wpedantic -O2 -std=c11 -I./include
LDFLAGS := -lm
PYTHON := python3

ifeq ($(OS),Windows_NT)
	EXE := .exe
else
	EXE :=
endif

TARGET := fhp-lga-sim$(EXE)
BUILD_DIR := build
SRCS := $(wildcard src/*.c)
OBJS := $(patsubst src/%.c,$(BUILD_DIR)/%.o,$(SRCS))

.PHONY: all build run test clean

all: build

build: $(TARGET)

$(TARGET): $(OBJS)
	$(CC) $(OBJS) -o $@ $(LDFLAGS)

$(BUILD_DIR)/%.o: src/%.c include/lga.h
	@mkdir -p $(BUILD_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

run: build
	./$(TARGET) -w 160 -h 80 -i 400 -r 1.5 -d 16 -s 42 -v 20 -o output/default

test: build
	@rm -rf output/smoke_a output/smoke_b
	./$(TARGET) -w 80 -h 40 -i 40 -r 1.2 -d 10 -s 42 -v 10 -o output/smoke_a
	./$(TARGET) -w 80 -h 40 -i 40 -r 1.2 -d 10 -s 42 -v 10 -o output/smoke_b
	@test -s output/smoke_a/frame_0000.ppm
	@test -s output/smoke_a/frame_0004.ppm
	@test -s output/smoke_a/result.txt
	@test -s output/smoke_a/grid.bin
	@cmp -s output/smoke_a/grid.bin output/smoke_b/grid.bin
	@$(PYTHON) scripts/visualize.py --input output/smoke_a --output output/smoke_a/viz --gif output/smoke_a/smoke.gif --scale 3
	@test -s output/smoke_a/viz/frame_0000.png
	@test -s output/smoke_a/viz/frame_0004.png
	@echo "[OK] Smoke-тест пройден: сборка, кадры PPM, grid.bin, детерминированность seed и PNG/GIF визуализация."

clean:
	rm -rf $(TARGET) lga.exe $(BUILD_DIR) output result.txt grid.bin
