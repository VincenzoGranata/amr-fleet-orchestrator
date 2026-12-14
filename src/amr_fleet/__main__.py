"""Command line entry point: ``python -m amr_fleet``."""

from __future__ import annotations

import argparse
import logging

from .api import build_demo_fleet, create_app
from .simulation import SimulationLoop
from .strategies import STRATEGIES


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="AMR fleet orchestrator demo server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--strategy", choices=sorted(STRATEGIES), default="nearest")
    parser.add_argument("--tick", type=float, default=0.5, help="simulation tick in seconds")
    parser.add_argument("--no-auto-missions", action="store_true",
                        help="do not generate random missions")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    fleet = build_demo_fleet(args.strategy)
    sim = SimulationLoop(fleet, interval=args.tick, auto_missions=not args.no_auto_missions)
    app = create_app(fleet, sim, autostart=True)
    app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
