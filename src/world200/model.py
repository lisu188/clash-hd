"""Checked storage and geometry for the experimental 200-tile world.

Public coordinates are (x=screen column, y=screen row), stored row-major.
Native entity records also store X then Y, but native terrain/map files use
X-major indexing and native visibility packs Y bits. Recovered variable names
are not an axis specification. Every adapter must convert its storage layout
explicitly. These offsets address separate buffers, never native gameData.
"""
from __future__ import annotations

from dataclasses import dataclass

WORLD_REVISION = "world200_v1"
MAX_DIMENSION = 200
PLAYER_COUNT = 5
ARMY_LIMIT = 500
BUILDING_LIMIT = 100
TERRAIN_CELL_BYTES = 14
NATIVE_STATE_BYTES = 586398


def integer(value: int, low: int, high: int, label: str) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be an integer in {low}..{high}")
    return value


@dataclass(frozen=True)
class WorldLayout:
    width: int = 200
    height: int = 200

    def __post_init__(self) -> None:
        integer(self.width, 1, MAX_DIMENSION, "world width")
        integer(self.height, 1, MAX_DIMENSION, "world height")

    @property
    def cell_count(self) -> int:
        return self.width * self.height

    @property
    def terrain_size(self) -> int:
        return self.cell_count * TERRAIN_CELL_BYTES

    @property
    def occupancy_size(self) -> int:
        return self.cell_count * 2

    @property
    def traps_size(self) -> int:
        return self.cell_count

    @property
    def visibility_stride(self) -> int:
        return (self.width + 7) // 8

    @property
    def player_visibility_size(self) -> int:
        return self.visibility_stride * self.height

    @property
    def visibility_size(self) -> int:
        return PLAYER_COUNT * self.player_visibility_size

    def index(self, x: int, y: int) -> int:
        integer(x, 0, self.width - 1, "column")
        integer(y, 0, self.height - 1, "row")
        return y * self.width + x

    def coordinates(self, index: int) -> tuple[int, int]:
        integer(index, 0, self.cell_count - 1, "cell index")
        y, x = divmod(index, self.width)
        return x, y

    def terrain_offset(self, x: int, y: int) -> int:
        return self.index(x, y) * TERRAIN_CELL_BYTES

    def occupancy_offset(self, x: int, y: int) -> int:
        return self.index(x, y) * 2

    def trap_offset(self, x: int, y: int) -> int:
        return self.index(x, y)

    def visibility_address(self, player: int, x: int, y: int) -> tuple[int, int]:
        integer(player, 0, PLAYER_COUNT - 1, "player")
        self.index(x, y)
        return (player * self.player_visibility_size + y * self.visibility_stride + x // 8,
                1 << (x % 8))


@dataclass(frozen=True)
class WorldBuffers:
    layout: WorldLayout
    terrain: bytes
    occupancy: bytes
    traps: bytes
    visibility: bytes

    def __post_init__(self) -> None:
        if type(self.layout) is not WorldLayout:
            raise ValueError("a checked expanded-world layout is required")
        for name, size in (("terrain", self.layout.terrain_size),
                           ("occupancy", self.layout.occupancy_size),
                           ("traps", self.layout.traps_size),
                           ("visibility", self.layout.visibility_size)):
            value = getattr(self, name)
            if type(value) is not bytes or len(value) != size:
                raise ValueError(f"{name} must contain exactly {size} immutable bytes")
        if any(value > 31 for value in self.traps):
            raise ValueError("trap masks must fit the five player bits")
        remainder = self.layout.width % 8
        if remainder:
            allowed = (1 << remainder) - 1
            stride = self.layout.visibility_stride
            if any(self.visibility[i] & ~allowed for i in range(stride - 1, len(self.visibility), stride)):
                raise ValueError("unused visibility bits must be zero")

    def visible(self, player: int, x: int, y: int) -> bool:
        byte, mask = self.layout.visibility_address(player, x, y)
        return bool(self.visibility[byte] & mask)


@dataclass(frozen=True)
class WorldView:
    """Pure Complete HD geometry; it does not relax the legacy renderer gate."""
    layout: WorldLayout
    scroll_x: int = 0
    scroll_y: int = 0
    screen_width: int = 1920
    screen_height: int = 1080

    def __post_init__(self) -> None:
        if type(self.layout) is not WorldLayout:
            raise ValueError("a checked expanded-world layout is required")
        if (type(self.screen_width) is not int or type(self.screen_height) is not int
                or (self.screen_width, self.screen_height) != (1920, 1080)):
            raise ValueError("world200 v1 geometry requires Complete HD 1920x1080")
        integer(self.scroll_x, 0, self.max_scroll[0], "camera column")
        integer(self.scroll_y, 0, self.max_scroll[1], "camera row")

    @property
    def full_tiles(self) -> tuple[int, int]:
        return (self.screen_width - 64) // 64, (self.screen_height - 32) // 64

    @property
    def max_scroll(self) -> tuple[int, int]:
        columns, rows = self.full_tiles
        return max(0, self.layout.width - columns), max(0, self.layout.height - rows)

    @property
    def minimap_origin(self) -> tuple[int, int]:
        return self.screen_width - 32 - (self.layout.width + 14), 16

    @property
    def minimap_content(self) -> tuple[int, int, int, int]:
        """Half-open terrain pixels, excluding native six-pixel top/left inset."""
        left, top = self.minimap_origin
        return left + 6, top + 6, left + 6 + self.layout.width, top + 6 + self.layout.height

    @property
    def minimap_outline(self) -> tuple[int, int, int, int]:
        """Half-open outline coverage, including the partially visible last tile."""
        left, top, _, _ = self.minimap_content
        columns = min(self.layout.width - self.scroll_x, (self.screen_width - 64 + 63) // 64)
        rows = min(self.layout.height - self.scroll_y, (self.screen_height - 32 + 63) // 64)
        x, y = left + self.scroll_x, top + self.scroll_y
        return x, y, x + columns, y + rows

    def minimap_world(self, pixel_x: int, pixel_y: int) -> tuple[int, int] | None:
        integer(pixel_x, 0, self.screen_width - 1, "screen column")
        integer(pixel_y, 0, self.screen_height - 1, "screen row")
        left, top, right, bottom = self.minimap_content
        if left <= pixel_x < right and top <= pixel_y < bottom:
            return pixel_x - left, pixel_y - top
        return None

    def camera_centered_on(self, x: int, y: int) -> tuple[int, int]:
        self.layout.index(x, y)
        return tuple(min(max(position - visible // 2, 0), maximum)
                     for position, visible, maximum in zip((x, y), self.full_tiles, self.max_scroll))
