import os


def is_bug(bug_id: str) -> bool:
    """QA benchmark: True when this planted bug is switched on via QA_BUG."""
    return os.environ.get("QA_BUG", "") == bug_id
