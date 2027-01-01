from dataclasses import replace
import json
from random import Random

import pytest
from clover_lab.backends.external import StrataBackend, TandemBackend, ExternalBackend
from clover_lab.backends.llama_cpp import LlamaCppBackend
from clover_lab.core.chat_store import ChatStore
from clover_lab.core.correction import NOTE, OLD, prepare_cases
from clover_lab.core.models import RuntimeSettings, GenerationSettings
from clover_lab.core.planning import plan_request, cost


def test_real_database_correction_and_isolation(tmp_path):
    db = ChatStore(tmp_path / 'chats.db')
    a = db.new_profile("Gardener")
    b = db.new_profile("Guest")
    cid = db.new_chat(a, 'Old')
    db.update_profile(a, 'Use one sentence', OLD)
    db.append(cid, 'Spare key?', OLD)
    db.update_profile(a, 'Use one sentence', NOTE)
    db = ChatStore(db.path)
    def submit(which, pid):
        system, pairs = db.context(which, pid, "Be precise")
        return plan_request(TandemBackend(), 'demo', RuntimeSettings(), GenerationSettings(),
                            system, 'What changed?', pairs)
    plan = submit(cid, a)
    assert NOTE in plan.payload['messages'][0]['content']
    assert OLD not in plan.payload['messages'][0]['content']
    assert plan.payload['messages'][-2] == {'role': 'assistant', 'content': OLD}
    assert json.loads(plan.as_text()) == plan.payload
    new = submit(db.new_chat(a, 'Fresh'), a)
    assert OLD not in str(new.payload) and NOTE in str(new.payload)
    guest = submit(db.new_chat(b, 'Empty'), b)
    assert 'Juniper' not in str(guest.payload)
    with pytest.raises(ValueError):
        submit(cid, b)
    assert db.turns(cid) == [('Spare key?', OLD)]


def test_required_context_and_reply_limit_are_never_cut():
    backend = TandemBackend()
    gen = GenerationSettings(max_tokens=256)
    runtime = RuntimeSettings(context_size=512)
    with pytest.raises(ValueError, match="No text was cut"):
        plan_request(backend, 'm', runtime, gen, '星'*200, 'hello')
    with pytest.raises(ValueError):
        plan_request(backend, 'm', runtime, replace(gen, max_tokens=512), '', 'hello')
    with pytest.raises(ValueError):
        plan_request(backend, 'm', runtime, gen, 'sys', '  ')
    p = plan_request(backend, 'm', runtime, gen, "Keep me", 'now',
                     [('a','b'), ('Too long', 'word'*300), ('last', 'reply')])
    assert p.included == 1 and p.omitted == 2
    assert [m['content'] for m in p.payload['messages']] == ['Keep me','last','reply','now']
    assert p.payload['max_tokens'] == 256


def test_budget_per_slot_and_adapter_controls():
    runtime = RuntimeSettings(context_size=16384, parallel_slots=4)
    generation = GenerationSettings(seed=20, top_k=42, min_p=.05)
    def make(b):
        return plan_request(b, 'm', runtime, generation, '', 'test', effort="high")
    local, tandem, strata, generic = map(make, (LlamaCppBackend(), TandemBackend(), StrataBackend(), ExternalBackend()))
    assert local.window == 4096 and local.payload['min_p'] == .05
    assert tandem.window == strata.window == 16384
    assert tandem.payload['seed'] == 20 and 'min_p' not in tandem.payload
    assert 'top_k' not in tandem.payload and 'reasoning_effort' not in tandem.payload
    assert strata.payload['reasoning_effort'] == "high" and strata.payload['top_k'] == 42
    assert 'seed' not in generic.payload and 'reasoning_effort' not in generic.payload
    assert all(plan.payload['model'] == 'm' for plan in (local,tandem,strata,generic))


def test_correction_preserves_differences_and_refuses_lost_history():
    backend = TandemBackend()
    a,b,c = prepare_cases(backend,'example',RuntimeSettings(),GenerationSettings())
    assert a.payload['messages'][0] == b.payload['messages'][0]
    assert NOTE in a.as_text() and OLD not in a.as_text()
    assert OLD in b.as_text() and NOTE in b.as_text()
    assert NOTE not in c.as_text() and OLD not in c.as_text()
    assert a.payload['messages'][-1] == b.payload['messages'][-1] == c.payload['messages'][-1]
    assert [p.included for p in [a,b,c]] == [0,1,0]
    with pytest.raises(ValueError, match="older reply"):
        prepare_cases(backend,'m',RuntimeSettings(context_size=512), GenerationSettings(max_tokens=260))


def test_3000_mixed_language_plans():
    r = Random(4821)
    included = omitted = refused = 0
    for _ in range(3000):
        window = r.choice((512,1024,2048,4096,8192,16384,65536))
        cap = r.choice((64,128,512,1024,2048,4096))
        def phrase():
            return r.choice(('book ', '本🐇', 'réponse ', '答えです。', 'shelf 31 ')) * r.randint(1,70)
        pairs = [(phrase(), phrase()) for i in range(r.randrange(10))]
        note, question = phrase().strip(), phrase().strip()
        try:
            plan = plan_request(TandemBackend(), 'model', RuntimeSettings(context_size=window),
                                GenerationSettings(max_tokens=cap), note, question, pairs)
        except ValueError:
            assert cost(note) + cost(question) + cap + max(96, min(1024, window//20)) > window
            refused += 1
            continue
        messages = plan.payload['messages']
        assert messages[0] == {'role':'system','content':note}
        assert messages[-1] == {'role':'user','content':question}
        assert [m['content'] for m in messages[1:-1]] == [s for pair in pairs[plan.omitted:] for s in pair]
        assert plan.included + plan.omitted == len(pairs)
        assert plan.prompt_tokens == sum(cost(m['content']) for m in messages)
        assert plan.prompt_tokens + cap + plan.margin <= window
        assert plan.payload['max_tokens'] == cap
        if plan.omitted:
            older = pairs[plan.omitted-1]
            assert plan.prompt_tokens + cap + plan.margin + sum(map(cost, older)) > window
            omitted += 1
        else:
            included += 1
    assert included and refused and omitted
    print(f"{included} fit completely, {omitted} fit with omission, {refused} over budget")


def test_legacy_chat_helper_does_not_slice_notes(tmp_path):
    store = ChatStore(tmp_path / 'legacy.db')
    pid = store.new_profile("Keeper")
    cid = store.new_chat(pid, "Long note")
    store.update_profile(pid, "", "The location has changed. " + NOTE)
    with pytest.raises(ValueError):
        store.messages(cid, pid, "", "Where?", budget_chars=30)
    assert NOTE in str(store.messages(cid, pid, "", "Where?"))
