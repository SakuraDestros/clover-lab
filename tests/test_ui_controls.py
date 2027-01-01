"""Optional real Qt smoke test. Runs on Windows setup when PySide6 is installed."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from clover_lab.ui.main_window import SafeSpinBox, SafeDoubleSpinBox, SafeComboBox

def test_wheel_does_not_change_controls():
    app=QApplication.instance() or QApplication([])
    spin=SafeSpinBox(); spin.setValue(40)
    double=SafeDoubleSpinBox(); double.setValue(.7)
    combo=SafeComboBox(); combo.addItems(['a','b'])
    for widget in (spin,double,combo):
        event=QWheelEvent(QPointF(1,1),QPointF(1,1),QPoint(),QPoint(0,120),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.ScrollUpdate,False)
        widget.wheelEvent(event); assert not event.isAccepted()
    assert spin.value()==40 and double.value()==.7 and combo.currentIndex()==0
