# Debug text rides on the main overlay. A second tkinter window on a side thread
# never appears over the game.
def set_lines(lines) -> None:
    from overlay import set_debug_lines
    set_debug_lines(lines)


def ensure() -> None:
    return None


def hide() -> None:
    set_lines([])
