"""Print only aggregate Chrome version and byte evidence from a local updater log."""

import base64
import json
import sys
from pathlib import Path

OLD = "159.0.8154.108"
NEW = "159.0.8154.113"


def evidence(paths, *, pipeline=False):
    offers = {}
    matches = set()
    for path in paths:
        with path.open() as f:
            for line in f:
                record = json.loads(line)
                if record.get("eventType") != "POST_REQUEST":
                    continue
                if pipeline and record.get("response"):
                    raw = base64.b64decode(record["response"])
                    if raw.startswith(b")]}'"):
                        raw = raw.partition(b"\n")[2]
                    if raw.startswith(b"{"):
                        for app in json.loads(raw).get("response", {}).get("apps", []):
                            check = app.get("updatecheck", {})
                            if (
                                app.get("appid") != "com.google.chrome"
                                or check.get("nextversion") != NEW
                            ):
                                continue
                            for entry in check.get("pipelines", []):
                                ops = entry["operations"]
                                offers[entry["pipeline_id"], ops[0].get("size")] = (
                                    tuple(op["type"] for op in ops)
                                )
                if not record.get("request"):
                    continue
                msg = json.loads(base64.b64decode(record["request"]))
                for app in msg["request"].get("apps", []):
                    if (
                        app.get("appid") != "com.google.chrome"
                        or app.get("version") != NEW
                    ):
                        continue
                    events = [
                        e
                        for e in app.get("events", [])
                        if e.get("previousversion") == OLD
                        and e.get("nextversion") == NEW
                    ]
                    downloads = [e for e in events if e.get("eventtype") == 14]
                    if len(downloads) != 1 or downloads[0].get("eventresult") != 1:
                        continue
                    if any(
                        e.get("eventtype") == 3 and e.get("eventresult") == 1
                        for e in events
                    ):
                        matches.add(
                            (
                                downloads[0]["downloaded"],
                                downloads[0].get("download_time_ms"),
                                downloads[0].get("pipeline_id"),
                            )
                        )
    if len(matches) != 1:
        raise ValueError("expected one distinct successful Chrome download")
    size, ms, key = matches.pop()
    if pipeline:
        return size, ms, offers[key, size]
    return size, ms


if __name__ == "__main__":
    count, ms, steps = evidence(map(Path, sys.argv[1:]), pipeline=True)
    print(OLD, NEW, count, ms, *steps)
