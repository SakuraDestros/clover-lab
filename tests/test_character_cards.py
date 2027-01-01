import json, pytest
from clover_lab.core.chat_store import ChatStore
from clover_lab.core.character_cards import import_card, export_card
from clover_lab.core.run_history import comparison_text

def test_card_import_export_does_not_copy_chat_or_overwrite(tmp_path):
    store=ChatStore(tmp_path/'db.sqlite'); pid=store.new_profile('A'); store.update_profile(pid,'Prompt','Memory')
    c=store.new_chat(pid,'secret'); store.append(c,'secret user','secret answer')
    path=tmp_path/'card.json'; export_card(store,pid,path)
    assert 'secret' not in path.read_text(); new=import_card(store,path)
    assert new!=pid and store.chats(new)==[]
    assert (new,'A (2)','Prompt','Memory') in store.profiles()
    path.write_text('{}');
    with pytest.raises(ValueError): import_card(store,path)

def test_compare_handles_old_and_estimated(tmp_path):
    path=tmp_path/'run.json'
    path.write_text(json.dumps({'schema_version':1,'model':{'name':'Qwen4'},'report':{'predicted_tokens_per_second':44.6,'speed_estimated':True},'output':{'response':'hi'}}))
    result=comparison_text(path); assert '44.6' in result and 'client estimate' in result and 'hi' in result
