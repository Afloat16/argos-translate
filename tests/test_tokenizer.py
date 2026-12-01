import io
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from argostranslate.apply_bpe import BPE
from argostranslate.tokenizer import BPETokenizer, SentencePieceTokenizer


@pytest.mark.parametrize(
    "text", ["user_name@example.com", "some_file.py", "snake_case", "plain text"]
)
def test_sentencepiece_preserves_literal_underscores(text):
    tokenizer = SentencePieceTokenizer(Path("unused.model"))
    tokenizer.processor = SimpleNamespace(decode_pieces=lambda tokens: text)
    assert tokenizer.decode([]) == text


def _reference_segments(word, codes, version):
    """Apply one complete ranked merge rule at a time, from left to right."""
    if version == (0, 1):
        pieces = list(word) + ["</w>"]
    else:
        pieces = list(word[:-1]) + [word[-1] + "</w>"]
    while True:
        applicable = [
            (codes[pair], pair) for pair in zip(pieces, pieces[1:]) if pair in codes
        ]
        if not applicable:
            break
        _, selected = min(applicable)
        merged = []
        i = 0
        while i < len(pieces):
            if tuple(pieces[i : i + 2]) == selected:
                merged.append("".join(selected))
                i += 2
            else:
                merged.append(pieces[i])
                i += 1
        pieces = merged
    if pieces[-1] == "</w>":
        pieces.pop()
    elif pieces[-1].endswith("</w>"):
        pieces[-1] = pieces[-1][:-4]
    return pieces


@pytest.mark.parametrize("version", [(0, 1), (0, 2)])
def test_bpe_matches_ranked_merge_reference(version):
    rng = random.Random(529)
    symbols = ["a", "b", "c", "é", "aa", "ab", "bc", "aaa"]
    symbols += [symbol + "</w>" for symbol in symbols] + ["</w>"]
    pairs = [(left, right) for left in symbols for right in symbols]
    for _ in range(100):
        rng.shuffle(pairs)
        selected = pairs[: rng.randrange(1, len(pairs))]
        code_text = "#version: {}.{}\n".format(*version)
        code_text += "\n".join(" ".join(pair) for pair in selected)
        bpe = BPE(io.StringIO(code_text), separator="~")
        words = ["".join(rng.choices("abcé", k=rng.randrange(1, 25))) for _ in range(5)]
        expected = []
        for word in words:
            pieces = _reference_segments(word, bpe.bpe_codes, version)
            expected.extend(piece + "~" for piece in pieces[:-1])
            expected.append(pieces[-1])
        assert bpe.segment_tokens(words) == expected
        assert bpe.segment_tokens(words) == expected


@pytest.mark.parametrize(
    "word, codes, expected",
    [
        ("aaaaZ", "aa a\na a\n", ["aa@@", "aa@@", "Z"]),
        ("aaaaaZ", "aa a\na a\n", ["aa@@", "aaa@@", "Z"]),
        ("abcZ", "ab c\nb c\na b\n", ["a@@", "bc@@", "Z"]),
        ("abc", "a b\nb c</w>\na b\n", ["ab@@", "c"]),
        ("ééééZ", "éé é\né é\n", ["éé@@", "éé@@", "Z"]),
    ],
)
def test_bpe_applies_all_occurrences_before_the_next_rank(word, codes, expected):
    bpe = BPE(io.StringIO("#version: 0.2\n" + codes))
    assert bpe.segment_tokens([word]) == expected


@pytest.mark.parametrize(
    "vocab, expected",
    [
        ({"abc"}, ["abc"]),
        ({"ab@@", "c"}, ["ab@@", "c"]),
        ({"a@@", "b@@", "c"}, ["a@@", "b@@", "c"]),
    ],
)
def test_bpe_preserves_vocabulary_backoff(vocab, expected):
    bpe = BPE(io.StringIO("#version: 0.2\na b\nab c</w>\n"), vocab=vocab)
    assert bpe.segment_tokens(["abc"]) == expected


def test_bpe_preserves_glossaries_and_line_whitespace():
    bpe = BPE(io.StringIO("#version: 0.2\na b\n"), glossaries=["USA"])
    assert bpe.process_line("  preUSApost USA\n") == (
        "  p@@ r@@ e@@ USA@@ p@@ o@@ s@@ t USA\n"
    )


class _CountedRanks(dict):
    def __init__(self, values):
        super().__init__(values)
        self.lookups = 0

    def get(self, *args):
        self.lookups += 1
        return super().get(*args)


@pytest.mark.parametrize("length", [256, 512])
def test_bpe_long_token_avoids_repeated_full_word_rank_scans(length):
    word = "".join(chr(0x4E00 + i) for i in range(length))
    codes = [word[:i] + " " + word[i] for i in range(1, length - 1)]
    codes.append(word[:-1] + " " + word[-1] + "</w>")
    bpe = BPE(io.StringIO("#version: 0.2\n" + "\n".join(codes)))
    bpe.bpe_codes = _CountedRanks(bpe.bpe_codes)
    assert bpe.segment_tokens([word]) == [word]
    assert bpe.bpe_codes.lookups <= 6 * length
    before_cached_call = bpe.bpe_codes.lookups
    assert bpe.segment_tokens([word]) == [word]
    assert bpe.bpe_codes.lookups == before_cached_call


def test_bpe_tokenizer_preserves_moses_encode_and_decode(tmp_path):
    codes = tmp_path / "bpe.codes"
    codes.write_text(
        "#version: 0.2\nh e\nhe l\nhel l\nhell o</w>\n"
        "w o\nwo r\nwor l\nworl d</w>\n",
        encoding="utf-8",
    )
    tokenizer = BPETokenizer(codes, "en", "en")
    expected = ["hello", ",", "world", "!"]
    assert tokenizer.encode("hello, world!") == expected
    assert tokenizer.encode("hello, world!") == expected
    assert tokenizer.decode(expected) == "hello, world!"
