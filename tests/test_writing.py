"""Writing changes one request. All assertions run without real model weights."""
import json
import pytest
from clover_lab.core.writing import WritingMode as Mode
from clover_lab.backends.external import TandemBackend, ExternalBackend, StrataBackend, PracticeBackend
from clover_lab.backends.llama_cpp import LlamaCppBackend
from clover_lab.core.models import GenerationSettings, RuntimeSettings, GenerationReport
from clover_lab.core.planning import plan_request, cost
from clover_lab.core.http_api import read_stats
from clover_lab.core.run_history import timing_lines
from clover_lab.core.correction import prepare_cases


def plan(mode=Mode.DEFAULT, backend=None, cap=4096, system="", window=16384, pairs=()):
    return plan_request(backend or TandemBackend(), "demo", RuntimeSettings(context_size=window),
                        GenerationSettings(max_tokens=cap, seed=7), system, "A story.", pairs, writing=mode)


def test_default_is_unchanged_and_does_not_create_a_system_message():
    assert plan().payload == {
        'model': 'demo', 'messages': [{'role': 'user', 'content': 'A story.'}],
        'seed': 7, 'max_tokens': 4096, 'temperature': .7, 'top_p': .95, 'stream': True,
        'stream_options': {'include_usage': True},
    }


@pytest.mark.parametrize('cap,expected', [(4096,128), (512,128), (256,64), (31,7), (3,0)])
def test_brief_uses_a_separate_allowance_inside_the_total(cap, expected):
    p = plan(Mode.BRIEF, cap=cap, system="Write in Japanese.", pairs=[("Keep?", "Yes.")])
    body = json.loads(p.as_text())
    assert body == p.payload
    assert p.writing == Mode.BRIEF and body['reasoning_budget_tokens'] == expected
    assert body['max_tokens'] == cap and 'chat_template_kwargs' not in body
    assert body['messages'][0]['content'] == 'Write in Japanese.\n\n' + Mode.BRIEF.instruction()
    assert [m['content'] for m in body['messages'][1:]] == ['Keep?', 'Yes.', 'A story.']
    assert p.included == 1 and p.prompt_tokens == sum(cost(m['content']) for m in body['messages'])


def test_direct_sends_boolean_and_no_other_reasoning_controls():
    p = plan(Mode.DIRECT)
    assert p.payload["chat_template_kwargs"]["enable_thinking"] is False
    assert "reasoning_budget_tokens" not in p.payload and "reasoning_effort" not in p.payload
    assert p.payload["max_tokens"] == 4096 and p.payload['messages'][0]['content'] == Mode.DIRECT.instruction()


@pytest.mark.parametrize("backend", [ExternalBackend(), LlamaCppBackend(), StrataBackend(), PracticeBackend()])
def test_non_tandem_fallback_uses_text_only(backend):
    guided = plan(Mode.PROMPT, backend)
    reference = plan(Mode.DEFAULT, backend, system=Mode.PROMPT.instruction())
    assert guided.payload == reference.payload
    assert Mode.available(backend.id) == (Mode.DEFAULT, Mode.PROMPT)
    for mode in [Mode.BRIEF, Mode.DIRECT]:
        with pytest.raises(ValueError, match='Tandem'):
            plan(mode, backend)


def test_budget_checks_include_the_added_instruction():
    # At 512 tokens, reserve 96, output 300. The pair fits only without the writing note.
    pairs = [('a' * 105, 'b' * 105)]
    assert plan(cap=300, window=512, pairs=pairs).included == 1
    assert plan(Mode.BRIEF, cap=300, window=512, pairs=pairs).omitted == 1
    assert plan(cap=390, window=512).payload['max_tokens'] == 390
    with pytest.raises(ValueError, match='No text was cut'):
        plan(Mode.BRIEF, cap=390, window=512)


def test_writing_and_correction_are_independent():
    b, r, g = TandemBackend(), RuntimeSettings(), GenerationSettings()
    fixed = [p.as_text() for p in prepare_cases(b, "demo", r, g)]
    for mode in Mode:
        plan_request(b, "demo", r, g, "Private note", "Story", writing=mode)
        after = prepare_cases(b, "demo", r, g)
        assert [p.as_text() for p in after] == fixed
        assert all(p.writing is Mode.DEFAULT for p in after)


@pytest.mark.parametrize("n,observed", [(0,0), (5,5), (20,20), (True,None), (-1,None),
                                         ("5",None), (21,None), (None,None)])
def test_thinking_tokens_must_come_from_valid_usage(n, observed):
    report = GenerationReport()
    read_stats(report, {'usage': {'completion_tokens': 20, 'completion_tokens_details': {'reasoning_tokens': n}}})
    assert report.reasoning_tokens == observed
    assert report.completion_tokens == 20


def test_first_answer_gap_is_not_a_token_estimate():
    rows = timing_lines({'ttft_seconds': .42, 'first_answer_seconds': 3.25, 'completion_tokens': 194})
    assert 'First token to first answer text: 2.830 s' in rows
    assert 'Thinking tokens: not reported' in rows
