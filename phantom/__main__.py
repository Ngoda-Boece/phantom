"""Ligne de commande : python -m phantom {serve,run,rerun,report,demo}"""
import argparse
import sys

from . import DEMO_DESTRUCTIVE_MISSION, DEMO_MISSION, db, orchestrator, report
from .mission import MissionParseError


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="phantom")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="interface locale")
    s.add_argument("--port", type=int, default=8765)

    r = sub.add_parser("run", help="créer une mission et l'exécuter")
    r.add_argument("mission")
    for sp in (r, rr := sub.add_parser("rerun", help="ré-exécuter une mission existante")):
        sp.add_argument("--site", default="v1", choices=["v1", "v2", "v3"])
        sp.add_argument("--approve", action="store_true", help="autoriser les actions destructives (site de démo)")
        sp.add_argument("--max-attempts", type=int, default=3)
    rr.add_argument("mission_id", type=int)

    rp = sub.add_parser("report", help="rapport d'une exécution, ou statistiques globales")
    rp.add_argument("run_id", type=int, nargs="?")

    sub.add_parser("demo", help="scénario complet : enregistrement, refonte, régression, action bloquée")
    args = p.parse_args(argv)
    if args.cmd == "rerun" and not db.get_mission(args.mission_id):
        print(f"Mission {args.mission_id} inconnue.", file=sys.stderr)
        return 2

    if args.cmd == "serve":
        from .web import serve
        serve(args.port)
    elif args.cmd == "run":
        try:
            mid = orchestrator.create_mission(args.mission)
        except MissionParseError as e:
            print("Mission refusée :\n  - " + "\n  - ".join(e.problems))
            return 2
        print(report.run_report_text(orchestrator.run_mission(mid, args.site, args.approve, args.max_attempts)))
    elif args.cmd == "rerun":
        print(report.run_report_text(orchestrator.run_mission(args.mission_id, args.site, args.approve, args.max_attempts)))
    elif args.cmd == "report":
        print(report.run_report_text(args.run_id) if args.run_id else report.stats_text())
    elif args.cmd == "demo":
        mid = orchestrator.create_mission(DEMO_MISSION)
        for site, label in (("v1", "enregistrement sur le site d'origine"),
                            ("v2", "le site a été refondu : réparation attendue"),
                            ("v3", "le site a une régression : échec attendu, signalé")):
            print(f"\n##### {label} #####")
            print(report.run_report_text(orchestrator.run_mission(mid, site)))
        did = orchestrator.create_mission(DEMO_DESTRUCTIVE_MISSION)
        print("\n##### action destructive sans approbation : blocage attendu #####")
        print(report.run_report_text(orchestrator.run_mission(did, "v1", approved=False)))
        print("\n##### " + "statistiques globales" + " #####")
        print(report.stats_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
