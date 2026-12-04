"""Entry point for the white-border version of the Instagram Adaptive Framing Tool."""
import sys

from adaptive_frame import main

if __name__ == "__main__":
    sys.exit(main(default_colour="white"))
