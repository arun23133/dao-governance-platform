import argparse
import json
import logging
import sys

from .config import Config
from .demo_data import seed_demo
from .errors import DaoError
from .server import serve
from .service import DaoService
from .store import JsonStore


def main(argv=None):
    logging.basicConfig(level=logging.INFO,
                        format="%(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(
        prog="dao-governance",
        description="DAO governance platform (fictional demo tokens)")
    ap.add_argument("--data", help="JSON data file (default: DAO_DATA or "
                    "data/dao.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", default=argparse.SUPPRESS,
                        help="JSON data file")
    sub.add_parser("demo", parents=[common],
                   help="seed labelled fictional demo DAO and show "
                        "proposals + analytics")
    s = sub.add_parser("serve", parents=[common],
                       help="run REST API + web demo UI")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--seed-demo", action="store_true")
    sub.add_parser("analytics", parents=[common])
    sub.add_parser("members", parents=[common])
    sub.add_parser("proposals", parents=[common])
    sub.add_parser("treasury", parents=[common])
    v = sub.add_parser("vote", parents=[common],
                       help="vote as JSON: member_id, choice")
    v.add_argument("proposal_id")
    v.add_argument("json")
    for name in ("finalize", "queue", "execute"):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("proposal_id")
    args = ap.parse_args(argv)
    try:
        cfg = Config.from_env()
        if args.cmd == "serve":
            cfg = Config(host=args.host or cfg.host,
                         port=cfg.port if args.port is None else args.port,
                         data_path=args.data or cfg.data_path)
            serve(cfg, seed=args.seed_demo)
            return 0
        svc = DaoService(JsonStore(args.data or cfg.data_path), cfg)
        if args.cmd == "demo":
            out = seed_demo(svc)
            if out.get("already_seeded"):
                print("Demo data already seeded in this data file; "
                      "use a fresh --data path to re-seed.")
            print("Demo DAO members (fictional):")
            for m in svc.list_members():
                print(f"  {m['id']}  {m['name']:<20} "
                      f"tokens={m['token_balance']:g}  "
                      f"voting_power={m['voting_power']:g}"
                      + (f"  delegates->{m['delegated_to']}"
                         if m["delegated_to"] else ""))
            print("\nDemo proposals:")
            for p in reversed(svc.list_proposals()):
                t = p["tally"]
                print(f"  {p['id']}  [{p['status']}]  {p['title']}  "
                      f"(for={t['for']:g} against={t['against']:g} "
                      f"abstain={t['abstain']:g} "
                      f"turnout={t['turnout_pct']:.1f}%)")
            print("\nAnalytics:")
            print(json.dumps(out["analytics"], indent=2))
        elif args.cmd == "analytics":
            print(json.dumps(svc.analytics(), indent=2))
        elif args.cmd == "members":
            print(json.dumps(svc.list_members(), indent=2))
        elif args.cmd == "proposals":
            print(json.dumps(svc.list_proposals(), indent=2))
        elif args.cmd == "treasury":
            print(json.dumps(svc.treasury(), indent=2))
        elif args.cmd == "vote":
            print(json.dumps(svc.vote(args.proposal_id,
                                      json.loads(args.json)), indent=2))
        elif args.cmd in ("finalize", "queue", "execute"):
            print(json.dumps(getattr(svc, args.cmd)(args.proposal_id),
                             indent=2))
        return 0
    except DaoError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError:
        print("error: argument is not valid JSON", file=sys.stderr)
        return 2
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
