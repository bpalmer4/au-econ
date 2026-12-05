# Type stubs for the parts of squarify this project uses (squarify ships no type information).
# Add a declaration here when the package starts using another part of squarify.

from collections.abc import Sequence

def normalize_sizes(sizes: Sequence[float], dx: float, dy: float) -> list[float]: ...
def squarify(sizes: Sequence[float], x: float, y: float, dx: float, dy: float) -> list[dict[str, float]]: ...
