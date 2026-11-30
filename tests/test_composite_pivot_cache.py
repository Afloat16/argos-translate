import pytest

from argostranslate import translate


class BeamTranslation(translate.IdentityTranslation):
    def __init__(self, results):
        super().__init__(translate.Language("en", "English"))
        self.results = results
        self.calls = []

    def hypotheses(self, text, num_hypotheses=4):
        self.calls.append((text, num_hypotheses))
        return [translate.Hypothesis(*item) for item in self.results[text]][
            :num_hypotheses
        ]


def as_pairs(hypotheses):
    return [(item.value, item.score) for item in hypotheses]


@pytest.mark.parametrize("cached_target", [False, True])
def test_interleaved_pivot_duplicates_reuse_inference(cached_target):
    source = BeamTranslation(
        {"source": [("pivot", -0.1), ("other", -0.3), ("pivot", -0.2), ("", -0.4)]}
    )
    target = BeamTranslation(
        {
            "pivot": [("one", -0.1), ("two", -0.2), ("three", -0.3), ("four", -0.4)],
            "other": [("one", -0.1), ("other", -0.3), ("three", -0.5), ("four", -0.7)],
            "": [("", 0.0)] * 4,
        }
    )
    second_leg = translate.CachedTranslation(target) if cached_target else target
    composite = translate.CompositeTranslation(source, second_leg)
    reference = [
        translate.Hypothesis(value, first_score + second_score)
        for pivot, first_score in source.results["source"]
        for value, second_score in target.results[pivot]
    ]
    reference.sort(reverse=True)

    result = composite.hypotheses("source", 4)

    assert as_pairs(result) == as_pairs(reference[:4])
    assert target.calls == [("pivot", 4), ("other", 4), ("", 4)]
    # Repeated final values remain separate candidates with their own scores.
    assert [item.value for item in result].count("one") == 2


def test_pivot_cache_does_not_survive_a_request_or_hypothesis_count_change():
    source = BeamTranslation({"source": [("pivot", 0.0)] * 4})
    target = BeamTranslation({"pivot": [("old", -0.1)] * 4})
    composite = translate.CompositeTranslation(source, target)

    assert composite.hypotheses("source", 4)[0].value == "old"
    target.results["pivot"] = [("new", -0.2)] * 4
    assert composite.hypotheses("source", 4)[0].value == "new"
    assert len(composite.hypotheses("source", 2)) == 2
    assert target.calls == [("pivot", 4), ("pivot", 4), ("pivot", 2)]


def test_empty_second_leg_results_are_reused():
    source = BeamTranslation({"source": [("pivot", 0.0)] * 4})
    target = BeamTranslation({"pivot": []})
    composite = translate.CompositeTranslation(source, target)

    assert composite.hypotheses("source", 4) == []
    assert target.calls == [("pivot", 4)]


def test_empty_first_leg_does_not_invoke_second_leg():
    source = BeamTranslation({"source": []})
    target = BeamTranslation({})

    assert translate.CompositeTranslation(source, target).hypotheses("source", 4) == []
    assert target.calls == []
