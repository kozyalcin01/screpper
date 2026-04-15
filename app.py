from pathlib import Path

from webscreper.ui import launch_app


def main() -> None:
    launch_app(Path(__file__).resolve().parent)


if __name__ == "__main__":
    main()
