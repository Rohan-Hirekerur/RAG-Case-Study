from app.settings import Settings
from app.storage.artifacts import ArtifactNotFoundError, ArtifactStore
from app.storage.db import Database


def test_key_ignores_param_order_but_not_values() -> None:
    base = {
        "kind": "chunks",
        "component_id": "chunker.fixed",
        "upstream_key": "abc",
        "version": "1",
    }
    key_a = ArtifactStore.make_key(params={"size": 512, "overlap": 64}, **base)
    key_b = ArtifactStore.make_key(params={"overlap": 64, "size": 512}, **base)
    key_c = ArtifactStore.make_key(params={"overlap": 64, "size": 256}, **base)
    assert key_a == key_b != key_c
    assert ArtifactStore.make_key(
        params={}, **{**base, "upstream_key": "xyz"}
    ) != ArtifactStore.make_key(params={}, **base)


async def test_json_round_trip_and_index_row(settings: Settings, db: Database) -> None:
    store = ArtifactStore(settings.artifacts_dir, db)
    key = ArtifactStore.make_key(
        kind="chunks",
        component_id="chunker.fixed",
        params={"size": 5},
        upstream_key=None,
        version="1",
    )
    assert not await store.exists(key)
    ref = await store.put_json(
        key=key,
        kind="chunks",
        payload={"chunks": ["a", "b"], "unicode": "café"},
        component_id="chunker.fixed",
        params={"size": 5},
        meta={"count": 2},
    )
    assert ref.size_bytes > 0 and ref.meta == {"count": 2}
    assert await store.exists(key)
    assert await store.get_json(key) == {"chunks": ["a", "b"], "unicode": "café"}
    assert (settings.artifacts_dir / ref.path).is_file()


async def test_missing_artifact_raises(settings: Settings, db: Database) -> None:
    store = ArtifactStore(settings.artifacts_dir, db)
    try:
        await store.get_json("0" * 64)
    except ArtifactNotFoundError:
        return
    raise AssertionError("expected ArtifactNotFoundError")
