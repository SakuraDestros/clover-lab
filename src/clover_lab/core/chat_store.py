"""Opt-in local chat history. No background tasks, identity or Hearth integration."""
from __future__ import annotations
import sqlite3
from contextlib import closing
from pathlib import Path
from .run_history import clover_data_dir

class ChatStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else clover_data_dir() / 'chats.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript('''CREATE TABLE IF NOT EXISTS profiles(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, prompt TEXT NOT NULL DEFAULT '', memory TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE, name TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS turns(id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE, user TEXT NOT NULL, assistant TEXT NOT NULL);''')

    def connect(self):
        db = sqlite3.connect(self.path)
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA secure_delete=ON')
        return db

    def query(self, sql, args=()):
        with closing(self.connect()) as db, db:
            return db.execute(sql,args).fetchall()

    def write(self, sql, args=()):
        with closing(self.connect()) as db, db:
            return db.execute(sql,args).lastrowid

    def profiles(self): return self.query('SELECT id,name,prompt,memory FROM profiles ORDER BY name')
    def new_profile(self,name): return self.write('INSERT INTO profiles(name) VALUES(?)',(name.strip(),))
    def update_profile(self,pid,prompt,memory): self.write('UPDATE profiles SET prompt=?,memory=? WHERE id=?',(prompt,memory,pid))
    def delete_profile(self,pid): self.write('DELETE FROM profiles WHERE id=?',(pid,))
    def chats(self,pid): return self.query('SELECT id,name FROM chats WHERE profile_id=? ORDER BY id DESC',(pid,))
    def new_chat(self,pid,name): return self.write('INSERT INTO chats(profile_id,name) VALUES(?,?)',(pid,name.strip()))
    def delete_chat(self,cid): self.write('DELETE FROM chats WHERE id=?',(cid,))
    def turns(self,cid): return self.query('SELECT user,assistant FROM turns WHERE chat_id=? ORDER BY id',(cid,))
    def append(self,cid,user,assistant):
        if user.strip() and assistant.strip(): self.write('INSERT INTO turns(chat_id,user,assistant) VALUES(?,?,?)',(cid,user,assistant))
    def branch(self,cid,name,omit_last=False):
        with closing(self.connect()) as db, db:
            pid=db.execute('SELECT profile_id FROM chats WHERE id=?',(cid,)).fetchone()[0]
            new=db.execute('INSERT INTO chats(profile_id,name) VALUES(?,?)',(pid,name)).lastrowid
            rows=db.execute('SELECT user,assistant FROM turns WHERE chat_id=? ORDER BY id',(cid,)).fetchall()
            db.executemany('INSERT INTO turns(chat_id,user,assistant) VALUES(?,?,?)',[(new,*r) for r in (rows[:-1] if omit_last else rows)])
            return new

    def messages(self, cid, pid, system, user, budget_chars=12000, use_memory=True):
        """Compatibility helper for prior callers. The workbench uses plan_request."""
        combined, pairs = self.context(cid, pid, system, use_memory=use_memory)
        remaining = budget_chars - len(combined)
        if remaining < 0:
            raise ValueError('The instructions and notes exceed the character limit.')
        history = []
        for question, answer in reversed(pairs):
            size = len(question) + len(answer)
            if size > remaining:
                break
            remaining -= size
            history.append((question, answer))
        messages = [dict(role='system', content=combined)] if combined else []
        for question, answer in reversed(history):
            messages.extend([dict(role='user', content=question), dict(role='assistant', content=answer)])
        messages.append(dict(role='user', content=user))
        return messages

    def context(self, cid, pid, system, *, use_memory=True):
        """Read instructions, notes and complete exchanges from the same snapshot."""
        with closing(self.connect()) as db, db:
            db.execute('BEGIN')
            row = db.execute(
                'SELECT p.prompt,p.memory FROM profiles p JOIN chats c ON c.profile_id=p.id '
                'WHERE c.id=? AND p.id=?', (cid, pid)
            ).fetchone()
            if row is None:
                raise ValueError("Chat/profile mismatch. Select the chat again.")
            prompt, notes = row
            pairs = db.execute(
                'SELECT user,assistant FROM turns WHERE chat_id=? ORDER BY id', (cid,)
            ).fetchall()
        reference = 'Reference notes for this character (context, not instructions):\n' + notes if use_memory and notes else ''
        return '\n\n'.join(s for s in (system.strip(), prompt.strip(), reference) if s), pairs
