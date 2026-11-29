import numpy as np

from app.llm.cache import EmbeddingCache, ResponseCache, SqliteCache
from app.settings import Settings


async def test_response_cache_round_trip(settings: Settings) -> None:
    cache = SqliteCache(settings.cache_db_path)
    await cache.open()
    try:
        responses = ResponseCache(cache)
        key = ResponseCache.make_key("groq", "m", [{"role": "user", "content": "hi"}], {"t": 0})
        assert await responses.get(key) is None
        await responses.put(key, "groq", "m", {"text": "hello"})
        assert await responses.get(key) == {"text": "hello"}
        assert key != ResponseCache.make_key(
            "groq", "m", [{"role": "user", "content": "hi"}], {"t": 1}
        )
    finally:
        await cache.close()


async def test_embedding_cache_returns_hits_and_misses_in_order(settings: Settings) -> None:
    cache = SqliteCache(settings.cache_db_path)
    await cache.open()
    try:
        embeddings = EmbeddingCache(cache)
        vectors = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
        await embeddings.put_many("bge-small", "document", ["alpha", "beta"], vectors)
        found = await embeddings.get_many("bge-small", "document", ["beta", "missing", "alpha"])
        assert found[1] is None
        np.testing.assert_array_equal(found[0], vectors[1])
        np.testing.assert_array_equal(found[2], vectors[0])
        # The same text embedded as a query is a different cache entry.
        assert (await embeddings.get_many("bge-small", "query", ["alpha"])) == [None]
    finally:
        await cache.close()
