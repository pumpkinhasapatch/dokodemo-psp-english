import os
import sys

DEFAULT_CHAR_WIDTHS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "char_widths.txt")
DEFAULT_MAX_WIDTH = 140
_DEFAULT_WIDTHS = None


def load_char_widths(file_path=DEFAULT_CHAR_WIDTHS_PATH):
    widths = {}
    with open(file_path, "r", encoding="utf-8") as file:
        for line in file:
            line = line.rstrip("\r\n")
            if not line or "=" not in line:
                continue
            char, width = line.split("=", 1)
            widths[char] = int(width)
    return widths


def modify_string(input_string, max_width, char_widths):
    total_width = 0
    last_space_index = -1

    i = 0
    while i < len(input_string):
        char = input_string[i]
        # Get character width, default to 10 if not found
        char_width = char_widths.get(char, 10)
        total_width += char_width

        # Track the last space index
        if char == " ":
            last_space_index = i

        # Check if the total width exceeds max_width
        if total_width > max_width:
            if last_space_index != -1:
                # Replace last space with "[LR]"
                input_string = input_string[:last_space_index] + "[LR]\n" + input_string[last_space_index + 1:]

            # Reset total width and last space index
            total_width = 0
            last_space_index = -1
            continue

        i += 1

    return input_string


def wrap_text(text, max_width=DEFAULT_MAX_WIDTH, widths=None):
    global _DEFAULT_WIDTHS
    if widths is None:
        if _DEFAULT_WIDTHS is None:
            _DEFAULT_WIDTHS = load_char_widths()
        widths = _DEFAULT_WIDTHS
    return modify_string(text, max_width, widths)


def main():
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    input_string = sys.stdin.read()
    result_string = wrap_text(input_string)
    print(result_string, end="")


if __name__ == "__main__":
    main()

