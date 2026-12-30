"""Small, local-only socket relays for adapters in separate loopback namespaces."""

import asyncio
import contextlib
import os
import signal
import socket
import sys
from pathlib import Path

LOCAL = "127.0.0.1"


async def pump(src, dst):
    while data := await src.read(131072):
        dst.write(data)
        await dst.drain()
    if dst.can_write_eof():
        dst.write_eof()


async def relay(r, w, endpoint):
    outgoing = None
    try:
        if isinstance(endpoint, int):
            other, outgoing = await asyncio.open_connection(LOCAL, endpoint)
        else:
            other, outgoing = await asyncio.open_unix_connection(endpoint)
        tasks = [asyncio.create_task(pump(r, outgoing)), asyncio.create_task(pump(other, w))]
        try:
            await asyncio.gather(*tasks)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except (OSError, ValueError, RuntimeError):
        # e.g. during service startup or after a client disconnects
        pass
    finally:
        for writer in (w, outgoing):
            if writer:
                writer.close()
                with contextlib.suppress(OSError, RuntimeError):
                    await writer.wait_closed()


async def launch(args, env, *, tcp=None, unix=None):
    os.umask(0o077)
    async with contextlib.AsyncExitStack() as stack:
        for port, path in (tcp or {}).items():
            server = await asyncio.start_server(lambda r, w, p=path: relay(r, w, p), LOCAL, port)
            await stack.enter_async_context(server)
        for path, port in (unix or {}).items():
            server = await asyncio.start_unix_server(lambda r, w, p=port: relay(r, w, p), path)
            await stack.enter_async_context(server)
        child = await asyncio.create_subprocess_exec(*map(str, args), env=env)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(
                sig, lambda s=sig: child.send_signal(s) if child.returncode is None else None
            )
        return await child.wait()


async def private(role, *args):
    if {n for _, n in socket.if_nameindex()} != {"lo"}:
        raise RuntimeError("Expected an isolated loopback interface")
    if role == "milvus":
        env = dict(
            PATH="/milvus/bin:/usr/local/cuda/bin:/usr/bin:/bin",
            HOME="/tmp",
            LANG="C.UTF-8",
            NVIDIA_VISIBLE_DEVICES="void",
            ETCD_USE_EMBED="true",
            ETCD_DATA_DIR="/var/lib/milvus/etcd",
            ETCD_CONFIG_PATH="/milvus/configs/embedEtcd.yaml",
            COMMON_STORAGETYPE="local",
            DEPLOY_MODE="STANDALONE",
            GOMAXPROCS="4",
            OMP_NUM_THREADS="4",
            OPENBLAS_NUM_THREADS="1",
            LD_PRELOAD="/milvus/lib/libjemalloc.so",
            LD_LIBRARY_PATH="/milvus/lib:/usr/local/cuda/lib64:/usr/lib",
            MALLOC_CONF="background_thread:true",
            NO_PROXY="*",
        )
        if any(Path(p).exists() for p in ("/dev/dri", "/dev/nvidia0", "/dev/kfd")):
            raise RuntimeError("Unexpected GPU device")
        print("Milvus · loopback namespace · CPU only", flush=True)
        return await launch(
            ["/milvus/bin/milvus", "run", "standalone"],
            env,
            unix={"/bridge/grpc.sock": 19530, "/bridge/health.sock": 9091},
        )
    if role not in {"api", "retrieval", "dataset"}:
        raise ValueError(role)
    tcp = {19530: "/mv/grpc.sock"}
    if role == "api":
        tcp[18202] = "/api/mcp.sock"
    return await launch(
        args, os.environ, tcp=tcp, unix={"/api/api.sock": 18102} if role == "api" else {}
    )


if __name__ == "__main__":
    sys.exit(asyncio.run(private(*sys.argv[1:])))
