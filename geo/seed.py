"""Run only the media + three catalog records of the pinned development seed."""

import importlib.util
import json
import os

from .settings import API, BASE, DATA, SRC


def main():
    os.umask(0o077)
    os.environ.update(
        GEONEMO_SEED_MEDIA_ROOT=str(DATA / "media"),
        GEONEMO_SEED_API_URL=API,
        NO_PROXY="127.0.0.1,localhost",
        no_proxy="127.0.0.1,localhost",
    )
    spec = importlib.util.spec_from_file_location(
        "upstream_seed", SRC / "deploy/development/seed-development.py"
    )
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    seed.PROJECT = "default"
    request = seed.request

    class CatalogSeeded(Exception):
        pass

    def once(method, path, **kwargs):
        if (
            method != "POST"
            or path != "/v1/catalog/ingest"
            or kwargs["json"]["collection"] != "preview-imagery"
        ):
            raise RuntimeError("Seed script changed, check the first operation")
        if len(kwargs["json"]["records"]) != 3:
            raise RuntimeError("Unexpected record count")
        result = request(method, path, **kwargs)
        (BASE / "artifacts/seed.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        )
        print("catalog ingest", sorted(result.keys()), flush=True)
        raise CatalogSeeded

    seed.request = once
    try:
        seed.main()
    except CatalogSeeded:
        return
    raise RuntimeError("Official seed did not ingest records")


if __name__ == "__main__":
    main()
