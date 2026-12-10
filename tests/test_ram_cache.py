"""Tests for RAM-only cache and instant per-mountpoint privacy purge."""

from galeria.core.ram_cache import RamCache


def test_ram_cache_purge_mountpoint():
    cache = RamCache(max_items=100)
    cache.put("/media/luks1", "/media/luks1/a.jpg", "img_a")
    cache.put("/media/luks1", "/media/luks1/.secret/b.jpg", "img_b")
    cache.put("/home", "/home/user/c.jpg", "img_c")

    purged = cache.purge_mountpoint("/media/luks1")
    assert purged == 2
    assert cache.get("/media/luks1", "/media/luks1/a.jpg") is None
    assert cache.get("/media/luks1", "/media/luks1/.secret/b.jpg") is None
    assert cache.get("/home", "/home/user/c.jpg") == "img_c"


def test_ram_cache_purge_hidden():
    cache = RamCache(max_items=100)
    cache.put("/vol", "/vol/fotos/a.jpg", "a")
    cache.put("/vol", "/vol/.oculto/b.jpg", "b")
    cache.put("/vol", "/vol/fotos/.c.png", "c")

    purged = cache.purge_hidden("/vol")
    assert purged == 2
    assert cache.get("/vol", "/vol/fotos/a.jpg") == "a"
    assert cache.get("/vol", "/vol/.oculto/b.jpg") is None
    assert cache.get("/vol", "/vol/fotos/.c.png") is None


def test_ram_cache_lru_eviction():
    cache = RamCache(max_items=2)
    cache.put("/v", "/v/1.jpg", 1)
    cache.put("/v", "/v/2.jpg", 2)
    assert cache.get("/v", "/v/1.jpg") == 1  # Refresh 1
    cache.put("/v", "/v/3.jpg", 3)  # Evicts 2
    assert cache.get("/v", "/v/2.jpg") is None
    assert cache.get("/v", "/v/1.jpg") == 1
    assert cache.get("/v", "/v/3.jpg") == 3
