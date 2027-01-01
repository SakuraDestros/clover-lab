import pytest
from clover_lab.core.chat_store import ChatStore

def test_history_memory_isolation_and_restart(tmp_path):
    db=ChatStore(tmp_path/'chats.sqlite3')
    a=db.new_profile('A'); b=db.new_profile('B')
    c=db.new_chat(a,'story'); d=db.new_chat(b,'story')
    db.update_profile(a,'You are a librarian','Hidden map in the library')
    db.append(c,'Hello','Welcome')
    db=ChatStore(db.path)
    m=db.messages(c,a,'Be concise','Next?')
    assert [x['role'] for x in m]==['system','user','assistant','user']
    assert 'Hidden map' in m[0]['content']
    assert 'Hidden map' not in str(db.messages(d,b,'','Next?'))
    assert 'Hidden map' not in str(db.messages(c,a,'','Next?',use_memory=False))
    with pytest.raises(ValueError): db.messages(c,b,'','Next?')

def test_branch_delete_and_budget(tmp_path):
    db=ChatStore(tmp_path/'chats.sqlite3'); p=db.new_profile('A'); c=db.new_chat(p,'main')
    db.append(c,'old'*100,'long'*100); db.append(c,'u','a'); db.append(c,'','ignored')
    assert len(db.turns(c))==2
    assert db.messages(c,p,'','now',budget_chars=2)==[{'role':'user','content':'u'},{'role':'assistant','content':'a'},{'role':'user','content':'now'}]
    b=db.branch(c,'retry',True); assert len(db.turns(b))==1; assert len(db.turns(c))==2
    db.delete_chat(b); assert db.turns(b)==[]
    db.delete_profile(p); assert db.chats(p)==[] and db.turns(c)==[]
