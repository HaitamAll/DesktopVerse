from __future__ import annotations

import unittest

from models.pet_state import WalkMovement


class WalkMovementTests(unittest.TestCase):
    def test_walks_at_the_configured_speed(self) -> None:
        movement = WalkMovement(x=100, y=500, direction=1, speed=50, min_x=0, max_x=1000)

        movement.advance(1.0)

        self.assertEqual(movement.position, (150, 500))
        self.assertEqual(movement.direction, 1)

    def test_bounces_at_the_right_edge(self) -> None:
        movement = WalkMovement(x=990, y=10, direction=1, speed=100, min_x=0, max_x=1000)

        movement.advance(0.5)

        self.assertEqual(movement.x, 1000)
        self.assertEqual(movement.direction, -1)

    def test_bounces_at_the_left_edge(self) -> None:
        movement = WalkMovement(x=5, y=10, direction=-1, speed=100, min_x=0, max_x=1000)

        movement.advance(0.5)

        self.assertEqual(movement.x, 0)
        self.assertEqual(movement.direction, 1)

    def test_starting_position_is_clamped(self) -> None:
        movement = WalkMovement(x=5000, y=0, direction=1, speed=40, min_x=10, max_x=800)

        self.assertEqual(movement.x, 800)

    def test_zero_or_negative_delta_does_nothing(self) -> None:
        movement = WalkMovement(x=300, y=0, direction=-1, speed=40, min_x=0, max_x=800)

        movement.advance(0)
        movement.advance(-2)

        self.assertEqual(movement.x, 300)


if __name__ == "__main__":
    unittest.main()
