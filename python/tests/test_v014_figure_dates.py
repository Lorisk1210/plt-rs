from pltrs.figure import Figure


def test_autofmt_xdate_skips_a_shared_colorbar():
    fig = Figure(layout="none")
    top, bottom = fig.subplots(2)
    image = bottom.imshow([[1, 2]])
    bar = fig.colorbar(image, ax=[top, bottom], orientation="horizontal")

    fig.autofmt_xdate(rotation=45)

    assert not top.get_xticklabels()
    assert bottom.get_xticklabels()[0].get_rotation() == 45
    assert bar.ax.get_xticklabels()[0].get_rotation() == 0
