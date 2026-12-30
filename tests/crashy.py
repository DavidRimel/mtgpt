"""A pool task that kills its worker process the first time it runs, to test
that evolve survives a worker dying mid-batch."""
import os


def square_or_die(flag_path: str, x: int) -> int:
    if x == 3 and not os.path.exists(flag_path):
        open(flag_path, "w").close()
        os._exit(1)  # the worker dies, as in a segfault
    return x * x


def raise_once(flag_path: str, x: int) -> int:
    """Raises (like a corrupted object would) the first time it sees 2."""
    if x == 2 and not os.path.exists(flag_path):
        open(flag_path, "w").close()
        raise TypeError("'Field' object is not iterable")
    return x * x


def always_raises(x: int) -> int:
    raise ValueError(f"real bug on {x}")
