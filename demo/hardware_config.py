import json
from pathlib import Path

DEFAULT = dict(
    pul17_pin=26,
    dir17_pin=6,
    ena17_pin=5,
    pul23_pin=23,
    dir23_pin=22,
    ena23_pin=24,
    forward_limit_pin=20,
    backward_limit_pin=21,
    dut_alignment_pin=7,
    home_position_pin=8
)

CONFIG = Path(__file__).resolve().with_name(
    "hardware_config.json"
)


def validate(data):
    if (
        not isinstance(data, dict)
        or set(data) != set(DEFAULT)
        or any(
            type(v) is not int or not 2 <= v <= 27
            for v in data.values()
        )
        or len(set(data.values())) != len(data)
    ):
        raise ValueError(
            "Assign every signal a unique BCM GPIO from 2 to 27."
        )

    return data


def save(data, path=CONFIG):
    data = validate(data)
    path = Path(path)

    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, indent=4),
        encoding="utf-8"
    )
    temp.replace(path)


def load(path=CONFIG):
    path = Path(path)

    print("Loading hardware config:", path.resolve())

    if not path.exists() or not path.read_text(
        encoding="utf-8"
    ).strip():
        raise ValueError(
            f"Hardware configuration is missing or empty: {path}"
        )

    try:
        data = json.loads(
            path.read_text(encoding="utf-8")
        )
    except json.JSONDecodeError as e:
        raise ValueError(
            f"Invalid hardware configuration: {path}: {e}"
        ) from e

    return validate(data)


if __name__ == "__main__":
    save(DEFAULT.copy())
    print("Default hardware configuration created.")