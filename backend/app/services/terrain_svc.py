"""Terrain world registry: built-in fictional worlds plus engineer-created revisions (TR-01..TR-03)."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..errors import ApiError
from ..models import TerrainRevision
from ..world import terrain as wt

CUSTOM_ID = re.compile(r"^FT-[A-Z0-9][A-Z0-9-]{2,40}$")


def seed_builtin(db: Session) -> None:
    """Register built-in worlds as revision 1. Their hashes are filled in when first computed."""
    for wid, b in wt.BUILTIN_WORLDS.items():
        if db.execute(select(TerrainRevision).where(TerrainRevision.world_id == wid, TerrainRevision.revision == b["revision"])).scalar():
            continue
        spec = wt.builtin_spec(wid)
        db.add(TerrainRevision(world_id=wid, revision=b["revision"], name=b["name"], biome=b["biome"], seed=b["seed"],
                               params=spec["params"], generator_version=wt.GENERATOR_VERSION, spec_hash=spec["spec_hash"],
                               world_sha384="NOT_YET_COMPUTED", measured_bytes=0, builtin=True, status="builtin",
                               created_by="USR-SYSTEM"))
    db.flush()


def _row_spec(r: TerrainRevision) -> dict[str, Any]:
    return wt.make_spec(r.world_id, r.biome, r.seed, r.revision, r.params, r.name)


def resolve(db: Session | None, world_id: str, revision: int | None = None) -> dict[str, Any]:
    """Spec of a world revision (latest if revision is None). Built-in worlds resolve without the database."""
    if db is not None:
        q = select(TerrainRevision).where(TerrainRevision.world_id == world_id)
        q = q.where(TerrainRevision.revision == revision) if revision else q.order_by(TerrainRevision.revision.desc())
        r = db.execute(q.limit(1)).scalar()
        if r is not None:
            return _row_spec(r)
    if world_id in wt.BUILTIN_WORLDS and (revision in (None, wt.BUILTIN_WORLDS[world_id]["revision"])):
        return wt.builtin_spec(world_id)
    raise ApiError(404, "TERRAIN_NOT_FOUND", f"Fictional terrain world {world_id} revision {revision or 'latest'} is not registered.")


def manifest(db: Session, world_id: str, revision: int | None = None) -> dict[str, Any]:
    spec = resolve(db, world_id, revision)
    man = wt.manifest(spec)
    r = db.execute(select(TerrainRevision).where(TerrainRevision.world_id == world_id,
                                                 TerrainRevision.revision == spec["revision"])).scalar()
    if r is not None and r.world_sha384 != man["world_sha384"]:
        r.world_sha384, r.measured_bytes = man["world_sha384"], man["measured_bytes"]
        db.commit()
    return man


def list_worlds(db: Session) -> list[dict[str, Any]]:
    out = []
    for r in db.execute(select(TerrainRevision).order_by(TerrainRevision.builtin.desc(), TerrainRevision.world_id,
                                                         TerrainRevision.revision)).scalars():
        out.append({"world_id": r.world_id, "revision": r.revision, "name": r.name, "biome": r.biome,
                    "biome_title": wt.BIOMES[r.biome]["title"], "seed": r.seed, "params": r.params, "builtin": r.builtin,
                    "status": r.status, "generator_version": r.generator_version, "spec_hash": r.spec_hash,
                    "world_sha384": r.world_sha384, "measured_bytes": r.measured_bytes, "created_by": r.created_by,
                    "created_at": r.created_at.isoformat() if r.created_at else None, "classification": "FICTIONAL-PROCEDURAL"})
    return out


def create_revision(db: Session, p, world_id: str, biome: str, seed: int, params: dict[str, Any], name: str) -> dict[str, Any]:
    if world_id in wt.BUILTIN_WORLDS:
        raise ApiError(409, "BUILTIN_WORLD", "Built-in worlds are immutable; create a new world id for a preset.")
    if not CUSTOM_ID.match(world_id):
        raise ApiError(422, "INVALID_WORLD_ID", "World id must look like FT-EXAMPLE-01 (upper case, digits, hyphens).")
    try:
        last = db.execute(select(func.max(TerrainRevision.revision)).where(TerrainRevision.world_id == world_id)).scalar() or 0
        spec = wt.make_spec(world_id, biome, seed, last + 1, params, name)
    except ValueError as e:
        raise ApiError(422, "INVALID_TERRAIN_SPEC", str(e))
    man = wt.manifest(spec)
    r = TerrainRevision(world_id=world_id, revision=spec["revision"], name=name, biome=biome, seed=seed, params=spec["params"],
                        generator_version=wt.GENERATOR_VERSION, spec_hash=spec["spec_hash"], world_sha384=man["world_sha384"],
                        measured_bytes=man["measured_bytes"], builtin=False, status="registered", created_by=p.id)
    db.add(r)
    audit.record(db, actor_id=p.id, actor_role=p.role, action="terrain.revision_created", resource_type="terrain",
                 resource_id=f"{world_id}@r{spec['revision']}", correlation_id=p.correlation_id,
                 detail={"biome": biome, "seed": seed, "params": spec["params"], "world_sha384": man["world_sha384"]}, commit=False)
    db.commit()
    return man
