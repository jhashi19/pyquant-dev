import argparse
import json
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

from .db import migrate
from .reference import REF_RULES, BUILD_RULES, PRICING_RULES, EXEC_RULES


def seed(base):
    def send(path, body=None):
        data = json.dumps(body, sort_keys=True).encode() if body is not None else None
        key = uuid5(NAMESPACE_URL, path + str(data))
        req = Request(
            base.rstrip("/") + "/api/v1" + path,
            data=data,
            headers={"Content-Type": "application/json", "X-Operation-Id": str(key)},
        )
        with urlopen(req, timeout=20) as response:
            return json.load(response)

    ref = send(
        "/reference-sets",
        {
            "set_key": "STANDARD",
            "version_no": 1,
            "valid_from": "2020-01-01T00:00:00+09:00",
            "rules": REF_RULES,
            "reason": "段階1の合成参照データ",
        },
    )
    rid = ref["ref_id"]
    send(f"/reference-sets/{rid}/validate", {})
    send(f"/reference-sets/{rid}/publish", {})
    print("R1", rid)
    for kind, key, rules in [
        ("BUILD", "B1", BUILD_RULES),
        ("PRICING", "P1", PRICING_RULES),
        ("EXECUTION", "E1", EXEC_RULES),
    ]:
        result = send(
            "/settings",
            {
                "kind": kind,
                "setting_key": key,
                "version_no": 1,
                "ref_id": rid,
                "rules": rules,
                "reason": "段階1の合成設定",
            },
        )
        sid = result["setting_id"]
        send(f"/settings/{sid}/publish", {})
        print(key, sid)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    sub.add_parser(
        "prepare-restored-db",
        help="Expire runtime registrations in a newly restored offline database",
    )
    sub.add_parser("seed").add_argument("--api", default="http://127.0.0.1:8000")
    sub.add_parser("worker").add_argument(
        "--role", choices=["IMPORT", "BUILD", "EVAL"], required=True
    )
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
    elif args.command == "prepare-restored-db":
        from .worker import prepare_restored_db

        prepare_restored_db()
    elif args.command == "seed":
        seed(args.api)
    else:
        from .worker import work

        work(args.role)


if __name__ == "__main__":
    main()
