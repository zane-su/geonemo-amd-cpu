"""Maritime MCP acceptance client. Independent from the read-only HTTP scope."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from time import monotonic

from geonemo.packs.maritime.client.vessel_detection import (
    VesselDetectionClient,
    VesselDetectionResult,
    VesselDetectionRun,
)
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from geo.reports import call
from geo.settings import save

from . import BASE, COLLECTION
from .client import services
from .profile import TOOLS, stdio_config
from .worker import identity

EVIDENCE = BASE / "evidence"
RECORDS = ("s1-20261020",) + tuple("s2-202610" + d for d in ("04", "09", "14", "19", "24"))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def path(record):
    check(record in RECORDS, "Unexpected record")
    folder = EVIDENCE / record
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


@asynccontextmanager
async def session():
    stdio = StdioServerParameters(**stdio_config())
    with (BASE / "mcp.log").open("a") as log:
        async with (
            stdio_client(stdio, errlog=log) as (read, write),
            ClientSession(read, write) as s,
        ):
            await s.initialize()
            present = {tool.name for tool in (await s.list_tools()).tools}
            check(set(TOOLS) <= present, "Missing tools " + repr(set(TOOLS) - present))
            visible = await call(s, "catalog_list_collections")
            check(COLLECTION in json.dumps(visible), "Missing collection")
            EVIDENCE.mkdir(mode=0o700, exist_ok=True)
            save(EVIDENCE / "collection.json", visible)
            yield s


def correct(run, record, run_id=None):
    parsed = VesselDetectionRun.model_validate(run)
    check(
        parsed.source.record_id == record
        and parsed.source.collection == COLLECTION
        and parsed.sensor.value == "sentinel-" + record[1]
        and (run_id is None or parsed.id == run_id)
        and re.fullmatch(r"[a-f0-9-]{36}", parsed.id),
        "Wrong run identity",
    )
    return parsed


async def submit(s, record, trial):
    folder = path(record)
    inv = json.loads((BASE / "inventory" / (record + ".json")).read_text())
    name = inv["metadata"]["filename"]
    found = await call(
        s, "catalog_search", collection=COLLECTION, filters={"filename": name}, limit=20
    )
    check(len(found["items"]) == 1 and not found.get("next_cursor"), "Ambiguous SAFE")
    exact = await call(
        s, "catalog_get_record", collection=COLLECTION, record_id=found["items"][0]["id"]
    )
    check(
        exact["id"] == record
        and exact["metadata"]["filename"] == name
        and exact["metadata"]["source_checksum"] == inv["metadata"]["source_checksum"],
        "Source identity changed",
    )
    save(folder / "catalog.json", {"search": found, "record": exact})
    worker = identity(record[:2])
    key = "maritime-amd-" + record + "-" + worker[-16:] + "-" + trial
    args = dict(collection=COLLECTION, record_id=exact["id"], idempotency_key=key)
    tool = f"sentinel_{record[1]}_vessel_detection_start"
    run = await call(s, tool, **args)
    parsed = correct(run, record)
    # Same key, same request, no double execution.
    second = await call(s, tool, **args)
    correct(second, record, parsed.id)
    work = folder / parsed.id
    work.mkdir(mode=0o700, exist_ok=True)
    if not (work / "start.json").is_file():
        save(work / "start.json", dict(tool=tool, args=args, run=run, repeat=second))
    save(folder / "current.json", dict(run_id=parsed.id, key=key, worker=worker))
    print(record, parsed.id, run["status"], "idempotent", flush=True)


def current(record):
    folder = path(record)
    job = json.loads((folder / "current.json").read_text())
    check(re.fullmatch(r"[a-f0-9-]{36}", job["run_id"]), "Invalid run ID")
    return folder / job["run_id"]


async def status(s, record):
    work = current(record)
    data = await call(s, "vessel_detection_get_status", run_id=work.name)
    run = correct(data, record, work.name)
    previous = work / "status.json"
    if not previous.exists() or json.loads(previous.read_text()) != data:
        save(previous, data)
        with (work / "history.jsonl").open("a") as stream:
            stream.write(
                json.dumps(dict(checked_at=datetime.now(timezone.utc).isoformat(), response=data))
                + "\n"
            )
        print(record, run.status.value, run.phase.value, run.error or "", flush=True)
    return run


async def collect(s, record, run):
    work = current(record)
    check(
        run.status.value == "succeeded" and run.result_available and work.name == run.id,
        "Run is incomplete",
    )
    pages = []
    ids = set()
    raw = []
    cursor = None
    cursors = set()
    header = None
    with services() as api:
        client = VesselDetectionClient(transport=api.transport)
        check(client.get_status(run.id) == run, "Status differs between SDK and MCP")
        while True:
            args = dict(run_id=run.id, limit=200)
            if cursor is not None:
                args["cursor"] = cursor
            data = await call(s, "vessel_detection_get_result", **args)
            page = VesselDetectionResult.model_validate(data)
            check(page == client.get_result(**args), "SDK and MCP differ")
            stable = page.model_dump(mode="json", exclude={"detections", "next_cursor"})
            if header is None:
                header = stable
            check(
                stable == header
                and page.run_id == run.id
                and page.sensor == run.sensor
                and page.source.record_id == record
                and page.source.collection == COLLECTION,
                "Page provenance changed",
            )
            check(
                page.provenance.worker_image == identity(record[:2])
                and "LOCAL_CPU_FP32_ADAPTATION_NO_CUDA_PARITY_CLAIM" in page.limitations,
                "Unexpected execution profile",
            )
            for d in page.detections:
                check(d.id not in ids, "Repeated candidate ID")
                ids.add(d.id)
                raw.append(d)
            pages.append(data)
            cursor = page.next_cursor
            if cursor is None:
                break
            check(
                cursor not in cursors and len(pages) <= 250 and page.detections, "Broken pagination"
            )
            cursors.add(cursor)
    check(len(ids) == page.total, "Incomplete result set")
    inv = json.loads((BASE / "inventory" / (record + ".json")).read_text())
    check(
        page.source.tree_sha256 == inv["metadata"]["source_checksum"]
        and page.source.canonical_product_name == inv["metadata"]["filename"],
        "Wrong product",
    )
    result = VesselDetectionResult.model_validate_json(
        (BASE / "runs" / run.id / "result.json").read_bytes()
    )
    check(
        tuple(raw) == result.detections
        and result.model_dump(mode="json", exclude={"detections", "next_cursor"}) == header,
        "Stored result does not match worker",
    )
    save(work / "pages.json", pages)
    proof = dict(
        record=record,
        run_id=run.id,
        pages=len(pages),
        count=page.total,
        worker_matches=True,
        rest_matches_mcp=True,
        idempotent=True,
        all_ids_unique=True,
        pages_sha256=hashlib.sha256((work / "pages.json").read_bytes()).hexdigest(),
    )
    for replay in sorted((BASE / "runs").glob("offline-" + record + "-*/result.json")):
        other = VesselDetectionResult.model_validate_json(replay.read_bytes())
        if other.provenance != result.provenance:
            continue
        equal = (
            other.source == result.source
            and other.detections == result.detections
            and other.limitations == result.limitations
            and other.total == result.total
        )
        proof["offline_run"] = other.run_id
        proof["offline_identical"] = equal
        check(equal, "Independent CPU run differs from API output")
    save(work / "proof.json", proof)
    print("RESULT", json.dumps(proof), flush=True)


async def main(args):
    records = args.records or RECORDS
    async with session() as s:
        if args.action in ("start", "run"):
            for record in records:
                await submit(s, record, args.trial)
            if args.action == "start":
                return
        pending = list(records)
        deadline = monotonic() + 8 * 3600
        failures = []
        while pending:
            for record in pending.copy():
                run = await status(s, record)
                if args.action == "status":
                    print(record, run.id, run.status.value, run.phase.value, run.error or "")
                    pending.remove(record)
                elif run.status.value == "succeeded":
                    await collect(s, record, run)
                    pending.remove(record)
                elif run.status.value in ("cancelled", "failed"):
                    print(record, "terminal", run.error, flush=True)
                    failures.append(record)
                    pending.remove(record)
            if pending:
                if monotonic() > deadline:
                    raise TimeoutError("No tasks cancelled; resume via watch")
                await asyncio.sleep(10)
        check(not failures, "No successful result for " + repr(failures))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "status", "run", "watch"))
    parser.add_argument("records", nargs="*")
    parser.add_argument("--trial", default="v1", type=str)
    args = parser.parse_args()
    check(re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", args.trial), "Bad trial name")
    asyncio.run(main(args))
