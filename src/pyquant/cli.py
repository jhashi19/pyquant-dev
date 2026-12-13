import argparse
import json
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

from .db import migrate
from .reference import (
    BUILD_RULES,
    EXEC_RULES,
    PRICING_RULES,
    REF_RULES,
    REF_RULES_2,
    SETTINGS_2,
    TERM_REF,
    TERM_SETTINGS,
)


def seed(base, stage=1, profile=None):
    term = profile == "term-irs"
    version = 1 if term else stage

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
            "set_key": "JPY_TERM" if term else "STANDARD",
            "version_no": version,
            "valid_from": "2020-01-01T00:00:00+09:00",
            "rules": TERM_REF if term else REF_RULES if stage == 1 else REF_RULES_2,
            "reason": f"段階{stage}の合成参照データ",
        },
    )
    rid = ref["ref_id"]
    send(f"/reference-sets/{rid}/validate", {})
    send(f"/reference-sets/{rid}/publish", {})
    print("JPY_TERM" if term else f"R{stage}", rid)
    settings = (
        {"BUILD": BUILD_RULES, "PRICING": PRICING_RULES, "EXECUTION": EXEC_RULES}
        if stage == 1
        else SETTINGS_2
    )
    profiles = (
        TERM_SETTINGS
        if term
        else {f"{kind[0]}{stage}": (kind, rules) for kind, rules in settings.items()}
    )
    for key, (kind, rules) in profiles.items():
        result = send(
            "/settings",
            {
                "kind": kind,
                "setting_key": key,
                "version_no": version,
                "ref_id": rid,
                "rules": rules,
                "reason": f"段階{stage}の合成設定",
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
    seed_parser = sub.add_parser("seed")
    seed_parser.add_argument("--api", default="http://127.0.0.1:8000")
    seed_parser.add_argument("--stage", type=int, choices=(1, 2), default=1)
    seed_parser.add_argument("--profile", choices=["term-irs"])
    from .worker import KINDS

    sub.add_parser("worker").add_argument("--role", choices=list(KINDS), required=True)
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
    elif args.command == "prepare-restored-db":
        from .worker import prepare_restored_db

        prepare_restored_db()
    elif args.command == "seed":
        if args.profile and args.stage != 2:
            parser.error("--profile term-irs requires --stage 2")
        seed(args.api, args.stage, args.profile)
    else:
        from .worker import work

        work(args.role)


if __name__ == "__main__":
    main()
