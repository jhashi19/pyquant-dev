"""Replay the Friday fixing example against a local API and its shared test clock."""

import argparse
import time
from pathlib import Path
from uuid import uuid4

import httpx


def replay(api, clock):
    def set_time(hour):
        pending = clock.with_name(clock.name + ".tmp")
        pending.write_text(f"2025-04-21T{hour}:00+09:00\n")
        pending.replace(clock)

    with httpx.Client(base_url=api.rstrip("/") + "/api/v1/") as client:

        def post(path, **kwargs):
            response = client.post(
                path, headers={"X-Operation-Id": str(uuid4())}, **kwargs
            )
            return response.raise_for_status().json()

        def get(path, **params):
            return client.get(path, params=params).raise_for_status().json()

        (ref,) = [
            r["ref_id"]
            for r in get("reference-sets")["items"]
            if r["set_key"] == "STANDARD"
            and r["version_no"] == 2
            and r["state"] == "PUBLISHED"
        ]
        set_time("10:05")
        with Path(__file__).with_name("fixing.csv").open("rb") as csv:
            batch = post(
                "fixing-imports",
                files={"file": ("fixing.csv", csv, "text/csv")},
                data={"ref_id": ref},
            )["import_id"]
        deadline = time.monotonic() + 30
        while (detail := get(f"fixing-imports/{batch}"))["status"] in (
            "QUEUED",
            "RUNNING",
        ):
            if time.monotonic() >= deadline:
                raise TimeoutError(f"取込ワーカーを確認してください {batch}")
            time.sleep(0.2)
        assert detail["status"] == "SUCCEEDED", detail
        (row,) = detail["rows"]
        assert detail["confirmed_count"] == 0 and row["normalized_value"] == "0.0365"
        first = post(
            "fixing-versions",
            json={"import_id": batch, "row_no": 2, "previous_version_id": None},
        )
        f1 = first["fixing_version_id"]
        set_time("10:10")
        post(
            f"fixing-versions/{f1}/confirm",
            json={
                "draft_token": first["draft_token"],
                "expected_current_version_id": None,
                "reason": "合成CSVを照合",
            },
        )

        set_time("12:45")
        manual = {
            "ref_id": ref,
            "index_id": "SYN-ON",
            "tenor": "ON",
            "observation_date": "2025-04-18",
            "published_at": "2025-04-21T12:30:00+09:00",
            "source": "SYNTHETIC",
        }
        second = post(
            "fixing-versions",
            json={
                **manual,
                "value": "7.30",
                "unit": "%",
                "previous_version_id": f1,
                "reason": "公表値訂正",
            },
        )
        f2 = second["fixing_version_id"]
        set_time("13:00")
        post(
            f"fixing-versions/{f2}/confirm",
            json={
                "draft_token": second["draft_token"],
                "expected_current_version_id": f1,
            },
        )
        for hour, expected in [
            ("10:09:59", []),
            ("10:10:00", [f1]),
            ("12:00:00", [f1]),
            ("12:59:59", [f1]),
            ("13:00:00", [f2]),
        ]:
            items = get(
                "fixings",
                index_id="SYN-ON",
                tenor="ON",
                observation_date_from="2025-04-18",
                observation_date_to="2025-04-18",
                as_of=f"2025-04-21T{hour}+09:00",
            )["items"]
            assert [v["fixing_version_id"] for v in items] == expected, items
            print(
                hour, [(v["fixing_version_id"], v["normalized_value"]) for v in items]
            )
        original = get(f"fixing-versions/{f1}")
        assert (original["import_id"], original["row_no"], original["raw_line"]) == (
            batch,
            2,
            row["raw_line"],
        )
        print(f"{batch} / 2", original["raw_line"])

        check = post(
            "fixing-versions",
            json={
                **manual,
                "value": "365",
                "unit": "bp",
                "previous_version_id": f2,
                "reason": "単位換算の照合",
            },
        )
        check_path = "fixing-versions/" + check["fixing_version_id"]
        assert get(check_path)["normalized_value"] == row["normalized_value"]
        post(
            check_path + "/discard",
            json={"draft_token": check["draft_token"], "reason": "単位換算の照合完了"},
        )
        print("365 bp =", row["normalized_value"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8002")
    parser.add_argument(
        "--clock", type=Path, required=True, help="APIとワーカーが使う試験時計ファイル"
    )
    args = parser.parse_args()
    replay(args.api, args.clock)
