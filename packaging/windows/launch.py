"""Start the bundled app on the user's computer."""
import argparse

from scoretranspose.web.app import run


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Open Score Transposer in your browser.")
    parser.add_argument("--port", type=int, default=8000, help="Local port (0 to let Windows choose).")
    parser.add_argument("--no-browser", action="store_true", help="Start the server without opening the browser.")
    args = parser.parse_args()
    run(port=args.port, open_browser=not args.no_browser)
