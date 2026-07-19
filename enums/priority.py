from enum import StrEnum


class Priority(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"

    @property
    def rank(self) -> int:
        """数值越小，业务优先级越高。"""

        return {Priority.P0: 0, Priority.P1: 1, Priority.P2: 2, Priority.P3: 3}[self]
