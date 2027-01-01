from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QComboBox, QLabel,
    QPushButton, QPlainTextEdit, QInputDialog, QMessageBox, QFileDialog)
from clover_lab.core.character_cards import import_card, export_card

class ChatDialog(QDialog):
    """Explicitly saved profiles and conversations, no automatic memory extraction."""
    def __init__(self, store, pid, cid, parent=None):
        super().__init__(parent)
        self.store=store; self.retry_prompt=None
        self.original = (pid, cid)
        self.removed_selection = False
        practice = getattr(parent, 'practice', None)
        self.setWindowTitle('Clover · Chats & Characters'); self.resize(680,520)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('Practice chats disappear on normal exit.' if practice else 'Saved chats stay on this computer. Character notes are shared only within that character.'))
        self.profiles=QComboBox(); self.chats=QComboBox()
        self.profile_prompt=QPlainTextEdit(); self.memory=QPlainTextEdit()
        self.profile_prompt.setPlaceholderText('Optional character instructions')
        self.memory.setPlaceholderText('Facts, story recap, preferences — manually maintained')
        def row(combo, buttons):
            r=QHBoxLayout(); r.addWidget(combo,1)
            for name,slot in buttons:
                if practice and name in ('Import card', 'Export card'):
                    continue
                b=QPushButton(name); b.clicked.connect(slot); r.addWidget(b)
            layout.addLayout(r)
        layout.addWidget(QLabel('Character profile'))
        row(self.profiles,[('New',self.new_profile),('Delete',self.delete_profile),('Import card',self.import_character),('Export card',self.export_character)])
        layout.addWidget(QLabel('Character instructions')); layout.addWidget(self.profile_prompt)
        layout.addWidget(QLabel('Character memory / summary')); layout.addWidget(self.memory)
        save=QPushButton('Save character instructions && memory'); save.clicked.connect(self.save); layout.addWidget(save)
        layout.addWidget(QLabel('Conversation'))
        row(self.chats,[('New',self.new_chat),('Delete',self.delete_chat)])
        r=QHBoxLayout()
        for name,slot in [('Branch',self.branch),('Retry last turn in branch',self.retry),('Use selected chat',self.accept)]:
            b=QPushButton(name); b.clicked.connect(slot); r.addWidget(b)
        layout.addLayout(r)
        self.profiles.currentIndexChanged.connect(self.refresh_chats)
        self.refresh_profiles(pid,cid)

    def selection(self):
        pid,cid=self.profiles.currentData(),self.chats.currentData()
        return (pid,cid) if pid is not None and cid is not None else (None,None)
    def refresh_profiles(self,pid=None,cid=None):
        self.profiles.blockSignals(True); self.profiles.clear()
        for i,name,_,_ in self.store.profiles(): self.profiles.addItem(name,i)
        if pid is not None: self.profiles.setCurrentIndex(max(0,self.profiles.findData(pid)))
        self.profiles.blockSignals(False); self.refresh_chats()
        if cid is not None and self.chats.findData(cid)>=0: self.chats.setCurrentIndex(self.chats.findData(cid))
    def refresh_chats(self,*_):
        pid=self.profiles.currentData(); self.chats.clear(); self.profile_prompt.clear(); self.memory.clear()
        for i,_,prompt,memory in self.store.profiles():
            if i==pid: self.profile_prompt.setPlainText(prompt); self.memory.setPlainText(memory)
        if pid is not None:
            for i,name in self.store.chats(pid): self.chats.addItem(name,i)
    def name(self,title):
        name,ok=QInputDialog.getText(self,title,'Name:'); return name.strip() if ok and name.strip() else None
    def new_profile(self):
        name=self.name('New character')
        if not name: return
        try: self.refresh_profiles(self.store.new_profile(name))
        except Exception as exc: QMessageBox.warning(self,'Could not create character',str(exc))
    def import_character(self):
        path,_=QFileDialog.getOpenFileName(self,'Import Clover card','','Clover JSON (*.json)')
        if path:
            try: self.refresh_profiles(import_card(self.store,path))
            except Exception as exc: QMessageBox.warning(self,'Import failed',str(exc))
    def export_character(self):
        pid=self.profiles.currentData()
        if pid is None: return
        if QMessageBox.question(self,'Export character','This exports character instructions and private notes, but not chat history. Continue?') != QMessageBox.StandardButton.Yes: return
        path,_=QFileDialog.getSaveFileName(self,'Export Clover card','character.json','Clover JSON (*.json)')
        if path:
            try: self.save(); export_card(self.store,pid,path)
            except Exception as exc: QMessageBox.warning(self,'Export failed',str(exc))
    def save(self):
        pid=self.profiles.currentData()
        if pid is not None: self.store.update_profile(pid,self.profile_prompt.toPlainText(),self.memory.toPlainText())
    def new_chat(self):
        pid=self.profiles.currentData()
        if pid is None: return
        name=self.name('New conversation')
        if name: self.save(); self.refresh_profiles(pid,self.store.new_chat(pid,name))
    def delete_profile(self):
        pid=self.profiles.currentData()
        if pid is not None and QMessageBox.question(self,'Delete character','Delete this character, its memory and all its chats?')==QMessageBox.StandardButton.Yes:
            if pid == self.original[0]:
                self.removed_selection = True
            self.store.delete_profile(pid); self.refresh_profiles()
    def delete_chat(self):
        pid,cid=self.selection()
        if cid is not None and QMessageBox.question(self,'Delete conversation','Permanently delete this conversation?')==QMessageBox.StandardButton.Yes:
            if cid == self.original[1]:
                self.removed_selection = True
            self.store.delete_chat(cid); self.refresh_profiles(pid)
    def branch(self):
        pid,cid=self.selection()
        if cid is None: return
        name=self.name('Branch conversation')
        if name: self.save(); self.refresh_profiles(pid,self.store.branch(cid,name))
    def retry(self):
        pid,cid=self.selection()
        if cid is None: return
        turns=self.store.turns(cid)
        if not turns: return
        self.save(); new=self.store.branch(cid,'Retry · '+self.chats.currentText(),omit_last=True)
        self.refresh_profiles(pid,new); self.retry_prompt=turns[-1][0]; self.accept()
    def accept(self):
        self.save(); super().accept()
