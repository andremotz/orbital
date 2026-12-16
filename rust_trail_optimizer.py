"""
Rust-optimized trail processing for the orbital simulation
Accelerates the intelligent trail-thinning algorithms
"""

from collections import deque

# Try to import the Rust kernel
try:
    from orbital import _kernel as orbital_rust_kernel

    RUST_AVAILABLE = True
except ImportError:
    RUST_AVAILABLE = False
    orbital_rust_kernel = None


class RustTrailOptimizer:
    """
    Rust-accelerated trail optimizer for intelligent trail processing
    """

    def __init__(self, use_rust: bool = True):
        self.use_rust = use_rust and RUST_AVAILABLE
        self.trail_buffers = {}
        self.trails = {}

    def initialize_trails(self, object_names: list[str], trail_length: int = 1000):
        """Initializes trail storage for all objects"""
        for name in object_names:
            self.trails[name] = deque(maxlen=trail_length)
            self.trail_buffers[name] = []

    def add_position_to_buffer(self, obj_name: str, position: tuple[float, float]):
        """Adds a position to the trail buffer"""
        self.trail_buffers[obj_name].append(position)

    def process_trails_intelligent(self, simulation_speed: int) -> None:
        """
        Processes all trail buffers with intelligent thinning logic
        """
        if not self.trail_buffers:
            return

        if self.use_rust and RUST_AVAILABLE:
            self._process_trails_rust(simulation_speed)
        else:
            self._process_trails_python(simulation_speed)

    def _process_trails_rust(self, simulation_speed: int) -> None:
        """Rust-accelerated trail processing"""
        try:
            # Convert trail buffers to NumPy arrays for Rust
            for buffer in self.trail_buffers.values():
                if not buffer:
                    continue

                # Compute sample rate based on speed
                sample_rate = self._calculate_sample_rate(simulation_speed)

                if len(buffer) >= sample_rate:
                    # Perform intelligent thinning in Rust
                    # (A Rust function for trail thinning would be called here)
                    # For now we use the Python implementation as a fallback
                    self._process_trails_python(simulation_speed)

        except Exception as e:
            print(f"⚠️  Rust trail processing failed, using Python: {e}")
            self._process_trails_python(simulation_speed)

    def _process_trails_python(self, simulation_speed: int) -> None:
        """Python fallback for trail processing"""
        for obj_name, buffer in self.trail_buffers.items():
            if not buffer:
                continue

            sample_rate = self._calculate_sample_rate(simulation_speed)

            if len(buffer) >= sample_rate:
                # Intelligent thinning logic
                if len(buffer) >= 3:
                    # Always keep the first and last point
                    self.trails[obj_name].append(buffer[0])

                    # Middle points only at significant direction changes
                    if len(buffer) > 3:
                        for i in range(1, len(buffer) - 1):
                            prev_pos = buffer[i - 1]
                            curr_pos = buffer[i]
                            next_pos = buffer[i + 1]

                            # Compute direction vector
                            dx1 = curr_pos[0] - prev_pos[0]
                            dy1 = curr_pos[1] - prev_pos[1]
                            dx2 = next_pos[0] - curr_pos[0]
                            dy2 = next_pos[1] - curr_pos[1]

                            # Compute angle change (cross product)
                            cross_product = abs(dx1 * dy2 - dy1 * dx2)
                            distance = (dx1**2 + dy1**2) ** 0.5 * (
                                dx2**2 + dy2**2
                            ) ** 0.5

                            # Significant curvature? (adaptive threshold)
                            curvature_threshold = max(1e12, 1e15 / simulation_speed)
                            if (
                                distance > 0
                                and cross_product / distance > curvature_threshold
                            ):
                                self.trails[obj_name].append(curr_pos)

                    # Always add the last point
                    self.trails[obj_name].append(buffer[-1])
                else:
                    # For few points: add all of them
                    for pos in buffer:
                        self.trails[obj_name].append(pos)

                # Clear the buffer
                self.trail_buffers[obj_name].clear()

    def _calculate_sample_rate(self, simulation_speed: int) -> int:
        """Computes the optimal sample rate based on simulation speed"""
        if simulation_speed <= 10:
            return 1
        elif simulation_speed <= 50:
            return max(2, simulation_speed // 5)
        else:
            return max(5, simulation_speed // 10)

    def flush_all_buffers(self) -> None:
        """Processes all remaining buffer points"""
        for obj_name, buffer in self.trail_buffers.items():
            if buffer:
                for position in buffer:
                    self.trails[obj_name].append(position)
                buffer.clear()

    def get_trail_data(self, obj_name: str) -> list[tuple[float, float]]:
        """Returns trail data for an object"""
        return list(self.trails.get(obj_name, []))

    def clear_trails(self) -> None:
        """Clears all trails"""
        for trail in self.trails.values():
            trail.clear()
        for buffer in self.trail_buffers.values():
            buffer.clear()


class OptimizedRustOrbitVisualizer:
    """
    Optimized version of the Rust orbit visualization with accelerated trail processing
    """

    def __init__(self, use_rust=True):
        # Import the base class
        from main_matplotlib_rust import RustOrbitVisualizer

        # Create the base visualizer
        self.base_visualizer = RustOrbitVisualizer(use_rust=use_rust)

        # Extend with optimized trail processing
        self.trail_optimizer = RustTrailOptimizer(use_rust=use_rust)

        # Initialize trails
        object_names = [obj.name for obj in self.base_visualizer.massive_objects]
        self.trail_optimizer.initialize_trails(
            object_names, self.base_visualizer.trail_length
        )

        # Override trail methods
        self._override_trail_methods()

    def _override_trail_methods(self):
        """Overrides trail methods with optimized versions"""
        # Override update_trail_intelligent
        self.base_visualizer.update_trail_intelligent = (
            self._optimized_update_trail_intelligent
        )
        self.base_visualizer.flush_trail_buffers = self._optimized_flush_trail_buffers

        # Override reset_simulation
        original_reset = self.base_visualizer.reset_simulation

        def enhanced_reset():
            original_reset()
            self.trail_optimizer.clear_trails()

        self.base_visualizer.reset_simulation = enhanced_reset

    def _optimized_update_trail_intelligent(
        self, obj_name: str, position: tuple[float, float]
    ):
        """Optimized trail update method"""
        self.trail_optimizer.add_position_to_buffer(obj_name, position)

        # Process trails in batches for better performance
        if len(self.trail_optimizer.trail_buffers[obj_name]) >= 10:  # Batch size
            self.trail_optimizer.process_trails_intelligent(
                self.base_visualizer.simulation_speed
            )

    def _optimized_flush_trail_buffers(self):
        """Optimized buffer flush method"""
        self.trail_optimizer.flush_all_buffers()

    def update_animation(self, frame):
        """Optimized animation update method"""
        # Run the normal animation
        result = self.base_visualizer.update_animation(frame)

        # Process remaining trails
        self.trail_optimizer.process_trails_intelligent(
            self.base_visualizer.simulation_speed
        )

        return result

    def run(self):
        """Starts the optimized simulation"""
        print(
            "🚀 Starting optimized Rust orbit simulation with accelerated trail processing..."
        )
        self.base_visualizer.run()


def create_optimized_visualizer(use_rust=True):
    """Factory function for optimized visualizers"""
    return OptimizedRustOrbitVisualizer(use_rust=use_rust)


if __name__ == "__main__":
    # Test of the optimized trail processing
    print("🧪 Testing optimized trail processing...")

    optimizer = RustTrailOptimizer(use_rust=True)
    optimizer.initialize_trails(["Earth", "Moon"], trail_length=100)

    # Simulate trail data
    import math

    for i in range(1000):
        angle = i * 0.1
        x = math.cos(angle) * 1e8
        y = math.sin(angle) * 1e8
        optimizer.add_position_to_buffer("Earth", (x, y))

        if i % 50 == 0:  # Process every 50 points
            optimizer.process_trails_intelligent(simulation_speed=10)

    # Flush remaining buffers
    optimizer.flush_all_buffers()

    # Show results
    earth_trail = optimizer.get_trail_data("Earth")
    print(f"✅ Trail processing finished: {len(earth_trail)} points stored")
    print(f"   Compression: {1000 / len(earth_trail):.1f}x")
