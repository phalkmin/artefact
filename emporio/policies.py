"""Policy manual (data/policies.md) split into numbered sections."""

import re
from functools import cache

from emporio.data import DATA_DIR

# Section 7 (service guidelines) and 10 are instructions for staff; they live in the system prompt.
TOPICS = {
    "store_info": 1,
    "hours": 2,
    "payment": 3,
    "returns": 4,
    "shipping": 5,
    "promotions": 6,
    "warranty": 8,
    "privacy": 9,
}


@cache
def _sections() -> dict[int, str]:
    text = (DATA_DIR / "policies.md").read_text(encoding="utf-8")
    parts = re.split(r"(?m)^(?=## \d+\.)", text)[1:]
    return {int(re.match(r"## (\d+)\.", p).group(1)): p.strip() for p in parts}


def get_policy(topic: str) -> str:
    return _sections()[TOPICS[topic]]
