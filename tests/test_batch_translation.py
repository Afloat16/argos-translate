import weakref
from types import SimpleNamespace

import pytest

from argostranslate import settings, translate


@pytest.fixture
def packaged(monkeypatch):
    monkeypatch.setattr(settings, "chunk_type", settings.ChunkType.NONE)
    monkeypatch.setattr(settings, "batch_size", 8)
    encoded = []
    calls = []

    def encode(text):
        encoded.append(text)
        return text.split()

    def infer(sentences, **kwargs):
        calls.append((sentences, kwargs, len(encoded)))
        prefix = kwargs["target_prefix"]
        return [
            SimpleNamespace(
                hypotheses=[
                    (prefix[index] if prefix else [])
                    + [f"{token}:{i}" for token in sentence]
                    for i in range(kwargs["num_hypotheses"])
                ],
                scores=[-len(sentence) - i for i in range(kwargs["num_hypotheses"])],
            )
            for index, sentence in enumerate(sentences)
        ]

    lang = translate.Language("en", "English")
    pkg = SimpleNamespace(
        packaged_sbd_path=None,
        target_prefix="<es>",
        tokenizer=SimpleNamespace(encode=encode, decode=" ".join),
    )
    translation = translate.PackageTranslation(lang, lang, pkg)
    translation.sentencizer = SimpleNamespace(
        split_sentences=lambda text: text.split("|") if text.strip() else []
    )
    translation.translator = SimpleNamespace(translate_batch=infer)
    return translation, encoded, calls


@pytest.mark.parametrize("count", [1, 3])
def test_batched_texts_keep_paragraphs_hypotheses_and_scores(packaged, count):
    translation, encoded, calls = packaged
    text = "a b|c\n\nred\n\nblue\n\ngreen"
    expected = translation.hypotheses(text, count)
    separate_calls = len(calls)
    calls.clear()
    encoded.clear()

    actual = translate.CachedTranslation(translation).hypotheses(text, count)

    assert separate_calls == 7
    assert len(calls) == 1
    assert [h.value for h in actual] == [h.value for h in expected]
    assert [h.score for h in actual] == [h.score for h in expected]
    assert actual[0].value == "a:0 b:0 c:0\n\nred:0\n\nblue:0\n\ngreen:0"
    assert [h.score for h in actual] == [-6 - 5 * i for i in range(count)]
    for sentences, kwargs, _ in calls:
        assert kwargs["target_prefix"] == [["<es>"]] * len(sentences)
        assert kwargs["num_hypotheses"] == count
        assert kwargs["batch_type"] == "tokens"
        assert kwargs["max_batch_size"] == 8


def test_cached_batch_reuses_unique_paragraphs_and_invalidates_counts(packaged):
    translation, encoded, calls = packaged
    cached = translate.CachedTranslation(translation)
    text = "red\nblue\nred\n\nblue\n"

    results = cached.hypotheses(text, 2)
    assert encoded == ["red", "blue"]
    assert len(calls) == 1
    assert [h.value for h in results] == [
        "red:0\nblue:0\nred:0\n\nblue:0\n",
        "red:1\nblue:1\nred:1\n\nblue:1\n",
    ]
    assert [h.score for h in results] == [-4, -8]
    cached.hypotheses(text, 2)
    assert len(calls) == 1

    cached.hypotheses("red\ngreen\ngreen", 2)
    assert encoded == ["red", "blue", "green"]
    assert set(cached.cache) == {"red", "green"}
    cached.hypotheses("green\ngreen", 3)
    assert encoded == ["red", "blue", "green", "green"]
    assert calls[-1][1]["num_hypotheses"] == 3


@pytest.mark.parametrize("whitespace", [False, True])
def test_tokenization_runs_incrementally_within_the_batch_budget(
    packaged, monkeypatch, whitespace
):
    translation, encoded, calls = packaged
    monkeypatch.setattr(settings, "batch_size", 3)
    inputs = [" " * (i + 1) if whitespace else f"word{i}" for i in range(12)]

    results = translate.CachedTranslation(translation).hypotheses("\n".join(inputs), 1)

    assert [call[2] for call in calls] == ([0] * 4 if whitespace else [3, 6, 9, 12])
    assert [len(call[0]) for call in calls] == ([0] * 4 if whitespace else [3] * 4)
    assert encoded == ([] if whitespace else inputs)
    assert results[0].value == "\n".join(
        "" if whitespace else f"{text}:0" for text in inputs
    )


def test_batch_budget_allows_one_oversized_paragraph(packaged, monkeypatch):
    translation, _, calls = packaged
    monkeypatch.setattr(settings, "batch_size", 3)
    results = translate.CachedTranslation(translation).hypotheses("a b\nc d e f\ng", 1)
    assert [sum(map(len, call[0])) for call in calls] == [2, 4, 1]
    assert results[0].value == "a:0 b:0\nc:0 d:0 e:0 f:0\ng:0"


def test_flushed_oversized_tokens_are_released_before_encoding_more(
    packaged, monkeypatch
):
    translation, _, _ = packaged
    monkeypatch.setattr(settings, "batch_size", 3)
    references = []

    class Tokens(list):
        pass

    def encode(text):
        if references:
            assert references[-1]() is None
        tokens = Tokens([text] * 4)
        references.append(weakref.ref(tokens))
        return tokens

    translation.pkg.tokenizer.encode = encode
    translation.translator.translate_batch = lambda sentences, **kwargs: [
        SimpleNamespace(hypotheses=[list(sentence)], scores=[-1])
        for sentence in sentences
    ]
    result = translate.CachedTranslation(translation).hypotheses("a\nb", 1)
    assert result[0].value == "a a a a\nb b b b"
    assert all(reference() is None for reference in references)


def test_later_batch_failure_preserves_previous_cache(packaged, monkeypatch):
    translation, encoded, calls = packaged
    monkeypatch.setattr(settings, "batch_size", 2)
    cached = translate.CachedTranslation(translation)
    cached.hypotheses("kept", 2)
    previous = cached.cache
    infer = translation.translator.translate_batch

    def fail_later(sentences, **kwargs):
        if any("c" in sentence for sentence in sentences):
            raise RuntimeError("inference failed")
        return infer(sentences, **kwargs)

    translation.translator.translate_batch = fail_later
    with pytest.raises(RuntimeError, match="inference failed"):
        cached.hypotheses("kept\na\nb\nc", 2)
    assert cached.cache is previous
    assert set(cached.cache) == {"kept"}

    translation.translator.translate_batch = infer
    results = cached.hypotheses("kept\na\nb\nc", 2)
    assert results[0].value == "kept:0\na:0\nb:0\nc:0"
    assert set(cached.cache) == {"kept", "a", "b", "c"}


def test_zero_token_sentences_keep_empty_paragraph_boundaries(packaged):
    translation, encoded, calls = packaged
    translation.sentencizer.split_sentences = lambda text: [text]
    results = translate.CachedTranslation(translation).hypotheses("\n \t \n\n", 2)
    assert encoded == ["", " \t "]
    assert len(calls) == 1
    assert [h.value for h in results] == ["\n\n\n"] * 2
    assert [h.score for h in results] == [0, -4]


@pytest.mark.parametrize("instance_override", [False, True])
def test_package_hypotheses_override_is_preserved(instance_override):
    class CustomTranslation(translate.PackageTranslation):
        def hypotheses(self, text, num_hypotheses=4):
            return [
                translate.Hypothesis(text.upper(), -i) for i in range(num_hypotheses)
            ]

    if instance_override:
        custom = translate.PackageTranslation.__new__(translate.PackageTranslation)
        custom.hypotheses = lambda text, count: CustomTranslation.hypotheses(
            custom, text, count
        )
    else:
        custom = CustomTranslation.__new__(CustomTranslation)
    custom.from_lang = custom.to_lang = translate.Language("en", "English")
    results = translate.CachedTranslation(custom).hypotheses("red\nblue", 2)
    assert [h.value for h in results] == ["RED\nBLUE", "RED\nBLUE"]
    assert [h.score for h in results] == [0, -2]


def test_default_batch_and_duck_typed_translation_keep_separate_calls():
    lang = translate.Language("en", "English")
    identity = translate.IdentityTranslation(lang)
    text = "\nred\nblue\n"
    assert [
        h.value for h in translate.CachedTranslation(identity).hypotheses(text, 2)
    ] == [text, text]

    calls = []

    def infer(text, count):
        calls.append(text)
        return [translate.Hypothesis(text.upper(), 0) for _ in range(count)]

    duck = SimpleNamespace(from_lang=lang, to_lang=lang, hypotheses=infer)
    cached = translate.CachedTranslation(duck)
    assert cached.hypotheses("red\nblue\nred", 1)[0].value == "RED\nBLUE\nRED"
    assert calls == ["red", "blue"]
