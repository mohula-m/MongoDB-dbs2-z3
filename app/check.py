"""Small helper for the scripts that check something (steps 3, 5, 6 and 7)."""
import sys

errors = []


def check(name, answer, expected):
    """Prints OK or ERROR. The content is never printed, because it can contain personal data."""
    result = "OK   "
    if answer != expected:
        result = "ERROR"
        errors.append(name)
    size = ""
    if isinstance(expected, list):
        size = f"({len(expected)} rows)"
    if isinstance(expected, int):
        size = f"({expected})"
    print(result, name, size, flush=True)


def finish():
    if errors:
        print(f"RESULT: {len(errors)} errors: {errors}")
        sys.exit(1)
    print("RESULT: everything is OK")
