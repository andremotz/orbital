import time
from collections import defaultdict

import pygame

from orbital.celestial_objects import get_massive_objects

# Import modular components
from orbital.constants import HEIGHT, WIDTH

# Import the Rust kernel
from orbital.rust_integration import PerformanceBenchmark, RustAcceleratedIntegrator
from orbital.viz.renderer import pygame_draw


def main():
    """Main function of the Rust-accelerated orbital simulation"""
    # initialize the pygame module
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    running = True

    # zoom = (10**-9) / 0.85 / 0.85 / 0.85 / 0.85 / 0.85 / 0.85 # Focus Sun
    zoom = 10**-6  # Focus Earth
    zoom = (
        (10**-6) / 1.2 / 1.2 / 1.2 / 1.2 / 1.2 / 1.2 / 1.2 / 1.2 / 1.2 / 1.2 / 1.2 / 1.2
    )  # Focus Chandrayaan-2
    scroll_x = 0
    scroll_y = 0
    keysPressed = defaultdict(bool)

    list_massiveobjects = get_massive_objects()

    # Don't call it 'time' -- that would shadow the module of the same name
    simulation_time = 0
    time_step = 60

    # Initialize the Rust-accelerated integrator
    integrator = RustAcceleratedIntegrator(use_rust=True)

    # Performance monitoring
    frame_count = 0
    last_fps_time = time.time()
    fps = 0

    print("🚀 Rust-accelerated orbital simulation started!")
    print("   Press 'b' for a performance benchmark")
    print("   Press 'r' to switch between Rust and Python")

    while running:
        frame_count += 1

        # Compute new states for all objects with the Rust kernel
        integrator.calculate_states_batch(
            list_massiveobjects, time_step, simulation_time
        )
        simulation_time += time_step

        # Event handling
        for event in pygame.event.get():
            # only do something if the event is of type QUIT
            if event.type == pygame.QUIT:
                # change the value to False, to exit the main loop
                running = False
            elif event.type in [pygame.KEYDOWN, pygame.KEYUP]:
                keysPressed[event.key] = event.type == pygame.KEYDOWN

        # Keyboard controls
        if keysPressed[pygame.K_DOWN]:
            zoom /= 0.85
            screen.fill((0, 0, 0))
        if keysPressed[pygame.K_UP]:
            zoom /= 1.2
            screen.fill((0, 0, 0))
        if keysPressed[pygame.K_ESCAPE]:
            return False
        if keysPressed[pygame.K_w]:
            scroll_y += 10
            screen.fill((0, 0, 0))
        if keysPressed[pygame.K_s]:
            scroll_y -= 10
            screen.fill((0, 0, 0))
        if keysPressed[pygame.K_a]:
            scroll_x += 10
            screen.fill((0, 0, 0))
        if keysPressed[pygame.K_d]:
            scroll_x -= 10
            screen.fill((0, 0, 0))

        # New keys for Rust features
        if keysPressed[pygame.K_b]:
            print("\n🔬 Running performance benchmark...")
            benchmark = PerformanceBenchmark()
            benchmark.benchmark_simulation(list_massiveobjects, time_steps=1000)
            keysPressed[pygame.K_b] = False  # Prevent repeated execution

        if keysPressed[pygame.K_r]:
            integrator.use_rust = not integrator.use_rust
            print(
                f"🔄 Integrator switched to: {'Rust' if integrator.use_rust else 'Python'}"
            )
            keysPressed[pygame.K_r] = False  # Prevent repeated execution

        # Rendering
        pygame_draw(
            list_massiveobjects, screen, zoom, scroll_x, scroll_y, simulation_time
        )

        # FPS calculation
        current_time = time.time()
        if current_time - last_fps_time >= 1.0:  # Every second
            fps = frame_count / (current_time - last_fps_time)
            frame_count = 0
            last_fps_time = current_time

            # Show performance info in the console
            integrator_type = "Rust" if integrator.use_rust else "Python"
            print(
                f"📊 FPS: {fps:.1f} | Integrator: {integrator_type} | Time: {simulation_time / 3600:.2f}h"
            )


def benchmark_mode():
    """Dedicated benchmark mode"""
    print("🔬 Performance benchmark mode")
    print("=" * 50)

    # Load objects
    list_massiveobjects = get_massive_objects()

    # Run the different benchmarks
    benchmark = PerformanceBenchmark()

    print("\n📊 Benchmark 1: standard simulation (1000 steps)")
    benchmark.benchmark_simulation(list_massiveobjects, time_steps=1000)

    print("\n📊 Benchmark 2: long simulation (10000 steps)")
    benchmark.benchmark_simulation(list_massiveobjects, time_steps=10000)

    print("\n📊 Benchmark 3: high frequency (10000 steps, 1s time step)")
    benchmark.benchmark_simulation(list_massiveobjects, time_steps=10000, time_step=1.0)

    print("\n✅ Benchmark finished!")
    print("   Use 'python main_rust_accelerated.py' for the normal simulation")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "benchmark":
        benchmark_mode()
    else:
        main()
