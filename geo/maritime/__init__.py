"""Local CPU adapter to the pinned NVIDIA GeoNeMo Maritime pack."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "geonemo/packs/maritime"
BASE = ROOT / "local/geo/maritime"
PRODUCTS = BASE / "products"
COLLECTION = "maritime-amd"
REVISION = "d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81"
LOCKS = Path(__file__).parent / "locks"
