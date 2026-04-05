from __future__ import annotations

import argparse
import sys

from ticket_finer.config import load_routes, load_settings
from ticket_finer.dashboard import run_dashboard_server
from ticket_finer.monitor import PriceMonitor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Monitor de menor preco de passagens")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Executa uma verificacao")
    run_parser.add_argument(
        "--routes-file",
        default="config/routes.yaml",
        help="Caminho para o arquivo YAML com as rotas",
    )

    dashboard_parser = subparsers.add_parser("dashboard", help="Inicia o painel web")
    dashboard_parser.add_argument("--host", default="127.0.0.1", help="Host para o servidor web")
    dashboard_parser.add_argument("--port", type=int, default=8765, help="Porta para o servidor web")
    dashboard_parser.add_argument(
        "--routes-file",
        default="config/routes.yaml",
        help="Caminho para o arquivo YAML com as rotas",
    )
    dashboard_parser.add_argument(
        "--poll-interval",
        type=int,
        default=21600,
        help="Intervalo entre coletas automaticas em segundos; use 0 para desativar",
    )

    return parser


def run_monitor(routes_file: str) -> int:
    settings = load_settings()
    routes = load_routes(routes_file)
    monitor = PriceMonitor(settings)

    try:
        for route in routes:
            result = monitor.check_route(route)
            if result.cheapest_offer is None:
                print(
                    f"[SEM OFERTAS] {route.origin}->{route.destination} "
                    f"{route.departure_date}/{route.return_date or '-'}"
                )
                continue

            offer = result.cheapest_offer
            status = "NOVO MENOR PRECO" if result.is_new_lowest else "preco observado"
            previous = (
                f"{result.previous_lowest:.2f} {offer.currency}"
                if result.previous_lowest is not None
                else "nenhum"
            )
            print(
                f"[{status}] {offer.origin}->{offer.destination} "
                f"{offer.departure_date}/{offer.return_date or '-'} | "
                f"{offer.price_total:.2f} {offer.currency} | "
                f"cias={offer.carrier_codes or 'N/A'} | escalas={offer.stops} | "
                f"menor anterior={previous}"
            )
    finally:
        monitor.close()

    return 0


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    settings = load_settings()

    if args.command == "run":
        return run_monitor(args.routes_file)
    if args.command == "dashboard":
        run_dashboard_server(
            settings.database_url,
            args.host,
            args.port,
            args.routes_file,
            args.poll_interval,
        )
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
