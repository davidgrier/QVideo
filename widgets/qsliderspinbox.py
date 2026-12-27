'''A slider with a spin box, kept in step.

A slider is dragged to find a value and a spin box is typed in to set it
exactly; pyqtgraph has a control of each, and nothing that offers both.
:class:`QSliderSpinBox` is one number with both, and a logarithmic scale for
a range of decades (an exposure time).  It has no camera in it.
:mod:`QVideo.lib._sliderspin` makes it a control of a
:class:`~pyqtgraph.parametertree.ParameterTree`, the parameter type
``'sliderspin'``.
'''
from __future__ import annotations

import decimal
import math
from typing import Any

from qtpy import QtCore, QtWidgets
from pyqtgraph import SpinBox, siScale
from pyqtgraph.functions import siApply, siParse

from QVideo.lib._slider import horizontalSlider

__all__ = ['QSliderSpinBox']

#: The positions of the slider for a range that is not a few whole steps.
_STEPS = 1000

#: A positive range that spans more than this ratio is logarithmic, unless
#: the caller says otherwise.
_LOG_RATIO = 100.

#: Significant digits on a logarithmic scale, where a step of the slider is
#: about the same fraction of the value everywhere.
_LOG_DIGITS = 4

#: The fewest significant digits, for a value that is small in its range, and
#: the most, unless the whole part has more.
_MIN_DIGITS = 3
_MAX_DIGITS = 6

#: The significant digits that a float has.
_FLOAT_DIGITS = 15


class _SpinBox(SpinBox):

    '''A spin box that shows as many digits as its owner says.  It keeps
    the whole number: only the text is rounded.  A number that is typed
    without a unit has the unit that was shown, and one that is out of range
    is refused: the owner says why.'''

    def __init__(self, owner: QSliderSpinBox) -> None:
        self._owner = owner
        super().__init__()

    def formatText(self) -> str:
        self.opts['decimals'] = self._owner._digits(
            float(self.value()), self.opts)
        return super().formatText()

    def interpret(self) -> Any:
        '''Return the value of the text, or ``False`` if it has none.

        pyqtgraph refuses a number without its unit, and says nothing.
        '''
        value = super().interpret()
        suffix, regex = self.opts['suffix'], self.opts['regex']
        if value is not False or not suffix:
            return value
        text = self.lineEdit().text().strip()
        match = regex.match(text)
        if match is None or match.group('number') != text:
            return False
        try:
            prefix = siParse(self.lastText, regex, suffix=suffix)[1]
            value = siApply(self.opts['evalFunc'](text.replace(',', '.')),
                            prefix)
        except (ValueError, ArithmeticError):
            return False
        if not math.isfinite(value):
            return False
        return int(value) if self.opts['int'] else value

    def fixup(self, text: str) -> str:
        '''Go back to the last value: Qt calls this when the user is done
        with a text that is not valid.'''
        value = self.interpret()
        if value is not False and not self.valueInRange(value):
            self._owner._refuse(value)
        return super().fixup(text)

    def formatNumber(self, number: Any,
                     rounding: str = decimal.ROUND_HALF_EVEN) -> str:
        '''Return *number* as text, with its unit.'''
        opts = self.opts
        scale, prefix = siScale(number) if opts['siPrefix'] else (1., '')
        value = decimal.Decimal(str(number)) * decimal.Decimal(str(scale))
        digits = _MAX_DIGITS
        if value.is_finite():           # 1200000, not 1.2e+06
            digits = max(digits, min(value.adjusted() + 1, _FLOAT_DIGITS))
        value = decimal.Context(prec=digits,
                                rounding=rounding).create_decimal(value)
        locale = self.locale()
        text = locale.toString(float(value), 'g', digits)
        text = text.replace(locale.groupSeparator(), '')
        return f'{text} {prefix}{opts["suffix"]}'.strip()


class QSliderSpinBox(QtWidgets.QWidget):

    '''A slider and a spin box for one number, kept in step.

    Parameters
    ----------
    parent : QWidget, optional
        The parent widget.
    value : float
        The first value.
    minimum, maximum : float
        The range, ``minimum < maximum``.
    integer : bool
        The value is a whole number.
    step : float
        The step of the arrows of the spin box.  A whole number that is
        chosen on the slider is on the grid of this step from *minimum*.
    log : bool or None
        A logarithmic slider.  ``None`` chooses: a range of real numbers that
        is positive and spans more than two decades is logarithmic, and a
        range of whole numbers is linear.
    **spin :
        Options for the spin box: ``suffix``, ``siPrefix``, ``dec``,
        ``decimals``, ``minStep``.  Without ``decimals``, the number of
        significant digits follows the range: a thousandth of a linear range
        is visible, and so is ``step``.

    Signals
    -------
    valueChanged(object)
        The user changed the value: they dragged the slider (at every step of
        the drag), or typed in or stepped the spin box.  Not emitted by
        :meth:`setValue`.

    A number that is typed and is out of range is not taken: the last value
    comes back, and a tool tip says what the range is.
    '''

    #: Emitted with the new value.
    valueChanged = QtCore.Signal(object)

    def __init__(self, parent: QtWidgets.QWidget | None = None, *,
                 value: float = 0.,
                 minimum: float = 0.,
                 maximum: float = 1.,
                 integer: bool = False,
                 step: float = 1.,
                 log: bool | None = None,
                 **spin: Any) -> None:
        super().__init__(parent)
        self._busy = False
        self._readOnlyFlag = False
        self._refusal = ''
        self._integer = bool(integer)
        self._step = float(step)
        self._log = log
        self._minimum = float(minimum)
        self._maximum = float(maximum)
        self._decimals = spin.pop('decimals', None)
        self.spin = _SpinBox(self)
        self.spin.setOpts(int=self._integer, step=self._step,
                          bounds=(self._minimum, self._maximum), **spin)
        if self._integer:
            self.spin.setOpts(minStep=1.)
        self.slider = horizontalSlider()
        self.slider.setMinimumWidth(60)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.spin)
        self._setSlider()
        self.setValue(value)
        self.slider.valueChanged.connect(self._sliderMoved)
        self.spin.sigValueChanged.connect(self._spinChanged)

    # ------------------------------------------------------------------
    # The value
    # ------------------------------------------------------------------

    def value(self) -> float | int:
        '''Return the value.'''
        return self.spin.value()

    def setValue(self, value: float) -> None:
        '''Show *value* in both.  Emits nothing.'''
        self._busy = True
        try:
            self.spin.setValue(value)
            self.slider.setValue(self._position(self.spin.value()))
        finally:
            self._busy = False

    # ------------------------------------------------------------------
    # The range and the scale
    # ------------------------------------------------------------------

    @property
    def minimum(self) -> float:
        '''The low end of the range.'''
        return self._minimum

    @property
    def maximum(self) -> float:
        '''The high end of the range.'''
        return self._maximum

    def setRange(self, minimum: float, maximum: float) -> None:
        '''Set the range.  The value is kept, and brought into the range by
        the spin box if it is outside.  Emits nothing.'''
        minimum, maximum = float(minimum), float(maximum)
        if (minimum, maximum) == (self._minimum, self._maximum):
            return
        self._minimum, self._maximum = minimum, maximum
        self._busy = True
        try:
            self.spin.setOpts(bounds=(minimum, maximum))
            self._setSlider()
            self.slider.setValue(self._position(self.spin.value()))
        finally:
            self._busy = False

    def setLogarithmic(self, log: bool | None) -> None:
        '''Choose the scale: ``True``, ``False``, or ``None`` to let the range
        choose.'''
        self._log = log
        self._busy = True
        try:
            self.spin.updateText()
            self.slider.setValue(self._position(self.spin.value()))
        finally:
            self._busy = False

    def isLogarithmic(self) -> bool:
        '''Return whether the slider is logarithmic.'''
        if self._minimum <= 0. or self._maximum <= self._minimum:
            return False
        if self._log is None:      # whole numbers are on a grid: linear
            return (not self._integer
                    and self._maximum / self._minimum > _LOG_RATIO)
        return bool(self._log)

    def _count(self) -> int:
        '''The number of steps of the slider: one for each whole step of a
        short range of whole numbers, and :data:`_STEPS` otherwise.'''
        if self._integer and not self.isLogarithmic() and self._step > 0:
            whole = round((self._maximum - self._minimum) / self._step)
            return max(1, min(_STEPS, whole))
        return _STEPS

    def _setSlider(self) -> None:
        '''Give the slider as many steps as the range needs.'''
        count = self._count() if self._maximum > self._minimum else 0
        self.slider.setRange(0, count)
        self.slider.setEnabled(count > 0 and not self._readOnlyFlag)

    def _position(self, value: float) -> int:
        '''Return the position of the slider for *value*.'''
        count = self.slider.maximum()
        if count == 0:
            return 0
        value = min(max(value, self._minimum), self._maximum)
        if self.isLogarithmic():
            fraction = (math.log(value / self._minimum)
                        / math.log(self._maximum / self._minimum))
        else:
            fraction = ((value - self._minimum)
                        / (self._maximum - self._minimum))
        return round(count * fraction)

    def _valueAt(self, position: int) -> float:
        '''Return the value for *position* of the slider.'''
        count = self.slider.maximum()
        fraction = position / count if count else 0.
        if self.isLogarithmic():
            value = self._minimum * (self._maximum / self._minimum
                                     ) ** fraction
        else:
            value = self._minimum + (self._maximum - self._minimum) * fraction
        if self._integer:
            if self._step > 1.:
                value = (self._minimum
                         + round((value - self._minimum) / self._step)
                         * self._step)
            value = round(value)
        return min(max(value, self._minimum), self._maximum)

    def _digits(self, value: float, opts: dict[str, Any]) -> int:
        '''Return how many significant digits of *value* to show.'''
        if self._decimals is not None:
            return self._decimals
        value = abs(value)
        if value == 0. or not math.isfinite(value):
            return _LOG_DIGITS
        first = math.floor(math.log10(value))
        if self.isLogarithmic():
            digits = _LOG_DIGITS
        else:
            finest = (self._maximum - self._minimum) / _STEPS
            digits = (first - math.floor(math.log10(finest)) + 1
                      if 0. < finest < math.inf else _MAX_DIGITS)
        step = float(opts['step'])
        if step > 0.:                       # an arrow changes the text
            digits = max(digits, first - math.floor(math.log10(step)) + 1)
        # Fewer digits than the whole part has would be shown as 1e+03.
        shown = value * siScale(value)[0] if opts['siPrefix'] else value
        return max(_MIN_DIGITS, min(digits, _MAX_DIGITS),
                   len(str(round(shown))))

    # ------------------------------------------------------------------
    # The user
    # ------------------------------------------------------------------

    @QtCore.Slot(int)
    def _sliderMoved(self, position: int) -> None:
        '''The slider moved: the spin box follows.'''
        if self._busy:
            return
        self._busy = True
        try:
            self.spin.setValue(self._valueAt(position))
        finally:
            self._busy = False
        self.valueChanged.emit(self.value())

    @QtCore.Slot(object)
    def _spinChanged(self, spin: SpinBox) -> None:
        '''The spin box changed: the slider follows.'''
        if self._busy:
            return
        self._busy = True
        try:
            self.slider.setValue(self._position(spin.value()))
        finally:
            self._busy = False
        self.valueChanged.emit(self.value())

    def _refuse(self, number: Any) -> None:
        '''The user typed *number*, which is out of range: say so.

        The limits are rounded into the range, so that a user who types what
        the message says is not refused again.  The message appears a moment
        later, because the change of focus that ends the typing also hides a
        tool tip.
        '''
        low = self.spin.formatNumber(self._minimum, decimal.ROUND_CEILING)
        high = self.spin.formatNumber(self._maximum, decimal.ROUND_FLOOR)
        self._refusal = (f'{self.spin.formatNumber(number)} is out of '
                         f'range: {low} to {high}')
        QtCore.QTimer.singleShot(0, self._showRefusal)

    @QtCore.Slot()
    def _showRefusal(self) -> None:
        '''Show why the number was not taken, below the spin box.'''
        if self.spin.isVisible():
            QtWidgets.QToolTip.showText(
                self.spin.mapToGlobal(self.spin.rect().bottomLeft()),
                self._refusal, self.spin)

    # ------------------------------------------------------------------
    # What a parameter tree asks of a control
    # ------------------------------------------------------------------

    def setOpts(self, **opts: Any) -> None:
        '''Pass options on to the spin box.'''
        if 'step' in opts:
            self._step = float(opts['step'])
        if 'decimals' in opts:
            self._decimals = opts.pop('decimals')
        self.spin.setOpts(**opts)
        self._setSlider()

    def setReadOnly(self, readOnly: bool) -> None:
        '''Make the control read only, or not.'''
        self._readOnlyFlag = bool(readOnly)
        self.spin.setReadOnly(readOnly)
        self._setSlider()

    def lineEdit(self) -> QtWidgets.QLineEdit:
        '''The line edit of the spin box.'''
        return self.spin.lineEdit()

    def selectNumber(self) -> None:
        '''Select the number in the spin box, for quick editing.'''
        self.spin.selectNumber()


if __name__ == '__main__':  # pragma: no cover
    import sys

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
        sys.argv)
    widget = QSliderSpinBox(minimum=1e-5, maximum=30., value=0.01,
                            suffix='s', siPrefix=True)
    widget.valueChanged.connect(print)
    widget.show()
    app.exec()
