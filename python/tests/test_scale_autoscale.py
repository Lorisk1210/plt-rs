"""Autoscaling a color norm with fixed limits."""

from unittest.mock import Mock

import numpy as np
import pytest

from pltrs import cm, colors, scale


@pytest.mark.parametrize("norm_class", [colors.SymLogNorm, colors.AsinhNorm])
def test_fixed_limits_skip_the_native_map(norm_class, monkeypatch):
    norm = norm_class(1, vmin=-1, vmax=1)
    mappable = cm.ScalarMappable(norm=norm)
    values = np.ma.array([[-8., -3.], [.5, np.nan]], mask=[[1, 0], [0, 0]])
    mappable.set_array(values)
    changes = []
    mappable.callbacks.connect("changed", lambda m: changes.append(m.get_clim()))

    with monkeypatch.context() as patch:
        patch.setattr(scale._scale, "transform", lambda *args: pytest.fail("mapped data"))
        mappable.autoscale_None()
        norm.autoscale_None(values.data)

    assert mappable.get_clim() == (-1, 1)
    assert not changes
    np.testing.assert_array_equal(mappable.get_array().mask, [[1, 0], [0, 1]])
    norm.vmin = None
    mappable.autoscale_None()
    assert mappable.get_clim() == (-3, 1)


def test_fixed_limits_still_validate_the_data():
    norm = colors.AsinhNorm(vmin=-1, vmax=1)
    with pytest.raises(ValueError, match="Input values must have shape"):
        norm.autoscale_None(np.ones((2, 2, 2)))
    with pytest.raises(TypeError):
        norm.autoscale_None(np.array(["bad"]))
    with pytest.raises(AssertionError):
        norm.autoscale_None(np.ma.array(1., mask=True))
    norm = colors.AsinhNorm(1e-20, vmin=-1, vmax=1)
    with np.errstate(over="warn"), pytest.warns(RuntimeWarning, match="overflow"):
        norm.autoscale_None(np.array([3e30], dtype=np.float32))
    with pytest.raises(OverflowError):
        colors.AsinhNorm(10**400, vmin=-1, vmax=1).autoscale_None(np.ones(2))


def test_fixed_limits_still_call_program_transforms():
    shapes = []

    def forward(values):
        shapes.append(values.shape)
        return values

    norm = colors.SymLogNorm(1, vmin=-1, vmax=1)
    norm._trf.transform_non_affine = forward
    norm.autoscale_None(np.ones(3))
    colors.FuncNorm((forward, np.exp), vmin=-1, vmax=1).autoscale_None(np.ones(4))
    assert shapes == [(3, 1), (4, 1)]


def test_fixed_limits_call_a_transform_spy(monkeypatch):
    norm = colors.AsinhNorm(vmin=-1, vmax=1)
    spy = Mock(spec=scale.AsinhTransform.transform_non_affine,
               wraps=norm._trf.transform_non_affine)
    monkeypatch.setattr(scale.AsinhTransform, "transform_non_affine", spy)
    norm.autoscale_None(np.ones(3))
    spy.assert_called_once()
    assert spy.call_args.args[0].shape == (3, 1)


@pytest.mark.parametrize("cls, name", [
    (scale.IdentityTransform, "transform"),
    (np.ma.MaskedArray, "reshape"),
])
def test_fixed_limits_still_call_class_overrides(cls, name, monkeypatch):
    def replaced(*args, **kwargs):
        raise ValueError("from override")

    norm = colors.SymLogNorm(1, vmin=-1, vmax=1)
    values = np.ma.array([1., 2.], mask=[0, 1])
    monkeypatch.setattr(cls, name, replaced)
    with pytest.raises(ValueError, match="from override"):
        norm.autoscale_None(values)


def test_fixed_limits_read_the_limits_after_validation(monkeypatch):
    norm = colors.SymLogNorm(1, vmin=-1, vmax=1)
    reads = []

    def read_limit(self):
        reads.append(self._vmin)
        return self._vmin

    monkeypatch.setattr(colors.Normalize, "vmin", property(read_limit))
    with pytest.raises(ValueError, match="Input values must have shape"):
        norm.autoscale_None(np.ones((2, 2, 2)))
    assert not reads
    norm.autoscale_None(np.ones(2))
    assert reads == [-1]


def test_fixed_limits_still_call_array_and_parameter_overrides():
    calls = []

    class Values(np.ndarray):
        def reshape(self, *args, **kwargs):
            calls.append("reshape")
            return super().reshape(*args, **kwargs)

    class Width(float):
        def __float__(self):
            calls.append("width")
            return super().__float__()

    values = np.ones(3).view(Values)
    colors.AsinhNorm(vmin=-1, vmax=1).autoscale_None(np.ma.array(values))
    colors.AsinhNorm(Width(1), vmin=-1, vmax=1).autoscale_None(np.ones(3))
    assert calls == ["reshape", "width"]
