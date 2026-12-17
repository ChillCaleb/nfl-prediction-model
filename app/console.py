"""Shared output helpers for the interactive command-line reports."""

import time


# Print an interactive report one word at a time.
def slow_print(text, delay=0.04):
    for word in text.split():
        print(word, end=' ', flush=True)
        time.sleep(delay)
    print()
