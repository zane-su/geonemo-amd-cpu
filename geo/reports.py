"""Run the official Similar Chips tour and verify GKB and MCP scope boundaries."""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx2
from geonemo.client import ArtifactDraft, EvidenceRef, Source
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

from .settings import BASE, CFG, DATASET, LOG, MCP, PY, READ, SRC, UI, VENV, WRITE, basic, save

ART = BASE / "artifacts"
B_ID = "gkb_01JMCPT0RS00000000000000B1"
COL = "preview-imagery"


def location(artifact):
    if (BASE / "current-ui/.amd-ready").is_file():
        return UI + "/gkb/" + artifact
    return artifact


@asynccontextmanager
async def readonly():
    async with (
        httpx2.AsyncClient(
            headers={"Authorization": "Bearer local"}, timeout=60, trust_env=False
        ) as http,
        streamable_http_client(MCP, http_client=http) as (read, write),
        ClientSession(read, write) as s,
    ):
        await s.initialize()
        yield s


async def call(session, tool, **params):
    x = await session.call_tool(tool, params)
    if x.is_error or not isinstance(x.structured_content, dict):
        raise RuntimeError(f"{tool} failed: {str(x.content)[:450]}")
    return x.structured_content


async def publish_b():
    async with readonly() as s:
        await call(s, "catalog_list_collections")
        hits = await call(
            s,
            "catalog_search",
            collection=COL,
            bbox=[-122.6, 37.6, -122.0, 37.9],
            filters={"platform": "fixture-sat"},
            limit=5,
        )
        rows = sorted(hits["items"], key=lambda x: x["metadata"]["cloud_cover"])
        assert [r["metadata"]["cloud_cover"] for r in rows] == [2.5, 8.0]
        first, second = rows
        best = first["id"]
        record = await call(s, "catalog_get_record", collection=COL, record_id=best)
        assert record["metadata"]["cloud_cover"] == 2.5
    draft = ArtifactDraft(
        artifact_id=B_ID,
        created_at=datetime(2026, 8, 3, tzinfo=UTC),
        kind="observation",
        title="旧金山湾区 · 两条合成卫星记录的云量对比",
        summary=f"在演示目录内，{best} 云量最低，为 2.5%。",
        source=Source(name="geonemo-amd-cloud", version="1"),
        confidence=0.9,
        finding=(
            f"在指定范围内筛选 fixture-sat 后有两条记录。{best} 的云量为 2.5%，"
            f"{second['id']} 为 8.0%，相差 5.5 个百分点。"
        ),
        evidence=[EvidenceRef(uri=f"catalog://{COL}/{x['id']}") for x in rows],
        limitations=["GeoNeMo 开发栈合成数据，仅用于演示查询。"],
        project_id="default",
    )
    params = dict(
        markdown=draft.render(),
        publication_requested=True,
        idempotency_key="geonemo-amd-cloud-v1-" + best,
    )
    stdio = StdioServerParameters(
        command=str(VENV / "bin/geonemo-mcp"),
        args=["--scope-file", str(WRITE)],
        env=dict(basic(), GEONEMO_SERVICES_TOKEN="local"),
    )
    with (LOG / "report-bridge.log").open("a") as log:
        async with (
            stdio_client(stdio, errlog=log) as (read, write),
            ClientSession(read, write) as s,
        ):
            await s.initialize()
            first = await call(s, "gkb_publish", **params)
            again = await call(s, "gkb_publish", **params)
            readback = await call(s, "gkb_get_artifact", artifact_id=B_ID)
    if not (ART / "cloud-publication.json").exists():
        save(ART / "cloud-publication.json", dict(first=first, again=again, readback=readback))
    print("Cloud GKB", first["receipt"]["artifact_id"], again["receipt"]["duplicate"], flush=True)
    assert first["receipt"]["artifact_id"] == again["receipt"]["artifact_id"] == B_ID
    assert first["receipt"]["durability"] == "committed" and again["receipt"]["duplicate"]
    async with readonly() as s:
        tools = [x.name for x in (await s.list_tools()).tools]
        denied = await s.call_tool("gkb_publish", params)
        # The pinned MCP advertises some tools globally and enforces scopes on invocation.
        assert denied.is_error and "outside the deployment scope" in str(denied.content)
        report = await call(s, "gkb_get_artifact", artifact_id=B_ID)
    data = json.dumps(report, ensure_ascii=False)
    assert "2.5%" in data and all(f"catalog://{COL}/{x['id']}" in data for x in rows)
    save(
        ART / "cloud-gkb.json",
        dict(
            id=B_ID,
            link=location(B_ID),
            report=report,
            write_denied=denied.is_error,
            denial=str(denied.content),
            advertised=tools,
            allowed=json.loads(READ.read_text())["allowed_tools"],
            duplicate=True,
            committed=True,
        ),
    )
    print(location(B_ID), "· read-only write denied")


async def tour():
    record = ART / "tour.json"
    if record.exists():
        aid = json.loads(record.read_text())["id"]
    else:
        scope = json.loads(READ.read_text())
        scope.update(
            allowed_tools=scope["allowed_tools"] + ["gkb_publish"], capabilities=["gkb.write"]
        )
        output = LOG / "tour.log"
        with TemporaryDirectory(dir=CFG, prefix="tour-") as tmp:
            f = Path(tmp) / "scope.json"
            save(f, scope)
            with output.open("w") as log:
                task = subprocess.run(
                    [
                        PY,
                        "-B",
                        SRC / "docs/examples/similar_chips_tour.py",
                        f,
                        "--near=33.673,-118.129",
                        "--date",
                        "2026-10-04",
                        "--limit",
                        "14",
                    ],
                    cwd=SRC,
                    stdout=log,
                    stderr=log,
                    env=dict(basic(), GEONEMO_SERVICES_TOKEN="local"),
                )
            if (f.parent / "tour.log").is_file():
                (f.parent / "tour.log").replace(LOG / "tour-bridge.log")
            if task.returncode:
                raise RuntimeError(f"Official tour failed. See {output}")
            data = output.read_text()
            aid = re.search(r"Open the finding: .*/gkb/(gkb_[A-Z0-9]{26})", data).group(1)
            (f.parent / "matches.json").replace(ART / "matches.json")
            save(record, dict(id=aid, link=location(aid)))
    async with readonly() as s:
        report = await call(s, "gkb_get_artifact", artifact_id=aid)
    matches = json.loads((ART / "matches.json").read_text())
    assert len(matches["matches"]) == 14
    refs = set(re.findall(r"retrieval://" + DATASET + r"/[\w-]+", json.dumps(report)))
    if len(refs) != 15:
        raise RuntimeError(f"Expected 15 evidence references, got {len(refs)}")
    save(
        ART / "tour-gkb.json",
        dict(id=aid, link=location(aid), report=report, refs=sorted(refs)),
    )
    print(location(aid), len(refs), "verified references")


if __name__ == "__main__":
    os.umask(0o077)
    asyncio.run({"cloud": publish_b, "tour": tour}[sys.argv[1]]())
