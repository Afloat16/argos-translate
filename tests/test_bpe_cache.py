import io
from concurrent.futures import ThreadPoolExecutor

import pytest

from argostranslate.apply_bpe import BPE

CODES = "#version: 0.2\na b\nab c\n0 0\n1 1\n"


def make_bpe(cache_size):
    return BPE(io.StringIO(CODES), cache_size=cache_size)


def test_unique_words_do_not_accumulate_forever():
    bpe = BPE(io.StringIO(CODES))
    for i in range(50010):
        bpe.segment_tokens([f"abc{i}"])
    assert len(bpe.cache) == 50000
    assert "abc0" not in bpe.cache
    assert "abc50009" in bpe.cache


def test_recent_words_survive_eviction():
    bpe = make_bpe(2)
    bpe.segment_tokens(["abc0", "abc1"])
    bpe.segment_tokens(["abc0", "abc2"])
    assert set(bpe.cache) == {"abc0", "abc2"}


@pytest.mark.parametrize("cache_size", [0, 1, 7, 64])
def test_eviction_preserves_segmentation(cache_size):
    reference = make_bpe(1000)
    bpe = make_bpe(cache_size)
    for words in (
        [f"abc{i}" for i in range(100)],
        ["abc0", "abc99", "café", "abc", "日本語", "abc0"],
        [f"abc{i}" for i in reversed(range(100))],
    ):
        assert bpe.segment_tokens(words) == reference.segment_tokens(words)
        assert len(bpe.cache) <= cache_size


def test_concurrent_cache_eviction_preserves_results():
    words = [f"abc{i}" for i in range(200)]
    reference = make_bpe(0)
    expected = {word: reference.segment_tokens([word]) for word in words}
    bpe = make_bpe(16)

    def encode_word(word):
        return bpe.segment_tokens([word])

    inputs = words * 8
    with ThreadPoolExecutor(max_workers=8) as pool:
        actual = list(pool.map(encode_word, inputs))
    assert actual == [expected[word] for word in inputs]
    assert len(bpe.cache) <= 16


def test_negative_cache_size_is_rejected():
    with pytest.raises(ValueError, match="cache_size"):
        make_bpe(-1)
