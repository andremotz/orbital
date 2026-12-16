from collections import defaultdict

import pygame

from orbital.celestial_objects import get_massive_objects

# Import modular components
from orbital.constants import HEIGHT, WIDTH
from orbital.physics.integrator import step
from orbital.viz.renderer import pygame_draw


def main():
    """Main function of the orbital simulation"""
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

    time = 0
    time_step = 60

    while running:
        # Advance all objects together by one time step
        step(list_massiveobjects, time_step, time)
        time += time_step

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

        # Rendering
        pygame_draw(list_massiveobjects, screen, zoom, scroll_x, scroll_y, time)


if __name__ == "__main__":
    main()
