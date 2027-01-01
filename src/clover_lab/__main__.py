import argparse
from clover_lab.ui.main_window import run_app


def main() -> int:
    parser = argparse.ArgumentParser(description='Clover Lab')
    parser.add_argument('--practice', action='store_true', help='Temporary, scripted local session')
    args = parser.parse_args()
    if args.practice:
        from clover_lab.practice import rehearsal
        with rehearsal() as session:
            return run_app(practice=session)
    return run_app()


if __name__ == "__main__":
    raise SystemExit(main())
