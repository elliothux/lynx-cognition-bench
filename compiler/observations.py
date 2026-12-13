import re

BROWSER = re.compile(r"(?i)(?:Google Chrome|Chrome tab|new tab|browser tab)(?: [^.!?]{0,50})?[.!?]?$")


def clean_text(value):
    value = "".join(ch for ch in value if ord(ch) < 0xE000 or ord(ch) > 0xF8FF)
    return "\n".join(BROWSER.sub("", line).strip() for line in value.splitlines()).strip()
