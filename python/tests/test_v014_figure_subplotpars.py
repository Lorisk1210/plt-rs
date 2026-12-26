from pltrs.figure import Figure


def test_updating_parameters_only_moves_new_subplots():
    fig = Figure(layout="none")
    ax = fig.add_subplot(211)
    initial = ax.get_position().x0

    fig.subplotpars.update(left=.4)
    assert ax.get_position().x0 == initial
    assert fig.add_subplot(212).get_position().x0 == .4

    fig.subplots_adjust()
    assert ax.get_position().x0 == .4


def test_subfigure_adjusts_only_its_local_axes():
    fig = Figure(layout="none")
    left, right = fig.subfigures(1, 2)
    child = left.subfigures()
    local = left.add_subplot()
    nested = child.add_subplot()
    sibling = right.add_subplot(211)
    initial = fig.subplotpars.left

    left.subplots_adjust(left=.4)

    assert local.get_position().x0 == .4
    assert local.get_in_layout()
    assert nested.get_position().x0 == initial
    assert sibling.get_position().x0 == initial
    assert fig.subplotpars is left.subplotpars is right.subplotpars
    assert right.add_subplot(212).get_position().x0 == .4


def test_subfigure_clear_resets_shared_parameters_without_moving_siblings():
    fig = Figure(layout="none")
    left, right = fig.subfigures(1, 2)
    params = fig.subplotpars
    initial = params.left
    sibling = right.add_subplot(211)
    fig.subplots_adjust(left=.4)

    left.clear()

    assert params.left == initial
    assert sibling.get_position().x0 == .4
    assert right.add_subplot(212).get_position().x0 == initial
