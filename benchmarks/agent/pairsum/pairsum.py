def has_pair(xs: list[int], target: int) -> bool:
    """Whether two items at different positions sum to `target`."""
    for i in range(len(xs)):
        for j in range(i + 1, len(xs)):
            if xs[i] + xs[j] == target:
                return True
    return False
