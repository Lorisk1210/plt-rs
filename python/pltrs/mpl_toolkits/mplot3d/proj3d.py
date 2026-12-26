"""
Various transforms used for by the 3D code (matplotlib's
``mpl_toolkits.mplot3d.proj3d``): homogeneous projection matrices, which
pltrs (Rust) computes with numpy's rounding.
"""

import numpy as np

from pltrs import _api
from pltrs._native import mplot3d as _mplot3d


def _vec3(v):
    """The three numbers of the sequence *v*."""
    x, y, z = np.asarray(v, dtype=float)
    return float(x), float(y), float(z)


def world_transformation(xmin, xmax,
                         ymin, ymax,
                         zmin, zmax, pb_aspect=None):
    """
    Produce a matrix that scales homogeneous coords in the specified ranges
    to [0, 1], or [0, pb_aspect[i]] if the plotbox aspect ratio is specified.
    """
    dx = xmax - xmin
    dy = ymax - ymin
    dz = zmax - zmin
    if pb_aspect is not None:
        ax, ay, az = pb_aspect
        dx /= ax
        dy /= ay
        dz /= az

    return np.array([[1/dx,    0,    0, -xmin/dx],
                     [   0, 1/dy,    0, -ymin/dy],
                     [   0,    0, 1/dz, -zmin/dz],
                     [   0,    0,    0,        1]])


def _view_axes(E, R, V, roll):
    """
    Get the unit viewing axes in data coordinates.

    Parameters
    ----------
    E : 3-element numpy array
        The coordinates of the eye/camera.
    R : 3-element numpy array
        The coordinates of the center of the view box.
    V : 3-element numpy array
        Unit vector in the direction of the vertical axis.
    roll : float
        The roll angle in radians.

    Returns
    -------
    u : 3-element numpy array
        Unit vector pointing towards the right of the screen.
    v : 3-element numpy array
        Unit vector pointing towards the top of the screen.
    w : 3-element numpy array
        Unit vector pointing out of the screen.
    """
    u, v, w = _mplot3d.view_axes(_vec3(E), _vec3(R), _vec3(V), float(roll))
    return np.array(u), np.array(v), np.array(w)


def _view_transformation_uvw(u, v, w, E):
    """
    Return the view transformation matrix.

    Parameters
    ----------
    u : 3-element numpy array
        Unit vector pointing towards the right of the screen.
    v : 3-element numpy array
        Unit vector pointing towards the top of the screen.
    w : 3-element numpy array
        Unit vector pointing out of the screen.
    E : 3-element numpy array
        The coordinates of the eye/camera.
    """
    return _mplot3d.view_transformation((_vec3(u), _vec3(v), _vec3(w)),
                                        _vec3(E))


def _persp_transformation(zfront, zback, focal_length):
    """The perspective projection between the planes *zfront* and
    *zback*."""
    return _mplot3d.persp_transformation(float(zfront), float(zback),
                                         float(focal_length))


def _ortho_transformation(zfront, zback):
    """The orthographic projection between the planes *zfront* and
    *zback*."""
    # Of the type of the planes, as matplotlib's matrix holds them with
    # integers: integer planes give an integer matrix.
    return _mplot3d.ortho_transformation(float(zfront), float(zback)).astype(
        np.array([zfront, zback, 0]).dtype)


def _vec_pad_ones(xs, ys, zs):
    """The points in homogeneous coordinates, a row per coordinate, as
    numpy makes the array of them (of coordinates of other lengths, none)."""
    if np.ma.isMA(xs) or np.ma.isMA(ys) or np.ma.isMA(zs):
        return np.ma.array([xs, ys, zs, np.ones_like(xs)])
    else:
        return np.array([xs, ys, zs, np.ones_like(xs)])


def _native_takes(vec, M):
    """Whether pltrs (Rust) projects the padded points *vec* through *M*:
    numbers through a 4 x 4 matrix of numbers, neither masked, the points
    finite (numpy's product warns on infinite ones)."""
    return (not np.ma.isMA(vec) and not np.ma.isMA(M) and np.shape(M) == (4, 4)
            and np.asarray(M).dtype.kind in "biuf" and vec.dtype.kind in "biuf"
            and vec.ndim <= 2 and not np.isinf(vec).any())


def _native_rows(vec, M, through):
    """The rows x, y and z of the padded points *vec* (numbers, see
    `_native_takes`) through *M* by the native function *through*."""
    columns = tuple(np.ravel(row).astype(float).tolist() for row in vec[:3])
    return np.reshape(through(np.asarray(M, dtype=float), columns),
                      (3,) + vec.shape[1:])


def _projected_rows(vec, M):
    """The rows x/w, y/w and z/w of the padded points *vec* through *M*
    (matplotlib's ``np.dot(M, vec.data)`` divided by its last row): by
    pltrs (Rust), else as numpy computes them, raising what it raises (for
    a matrix of no 4 x 4 numbers, the matrix of an axes not drawn yet)."""
    if _native_takes(vec, M):
        return _native_rows(vec, M, _mplot3d.transform)
    vecw = np.dot(M, vec.data)
    return vecw[0:3] / vecw[3]


def _divide_masked_points(vecr):
    # Limit both the temporary arrays and the work to repeat on overflow.
    block_size = 1024
    for start in range(0, vecr.shape[1], block_size):
        w = vecr[3, start:start + block_size]
        # Skip the whole point if w is masked or zero.
        indices = start + np.flatnonzero((w != 0).filled(False))
        if not indices.size:
            continue
        points = vecr[:, indices]
        try:
            with np.errstate(over="raise", under="raise"):
                vecr[:, indices] = points / points[3]
        except FloatingPointError:
            # Repeat only this block to keep NumPy's warning count.
            for i in indices:
                vecr[:, i] = vecr[:, i] / vecr[3, i]


def inv_transform(xs, ys, zs, invM):
    """
    Transform the points by the inverse of the projection matrix, *invM*.
    """
    vec = _vec_pad_ones(xs, ys, zs)
    if _native_takes(vec, invM):
        # matplotlib divides each point by its w unless that is zero.
        rows = _native_rows(vec.reshape((4, -1)), invM, _mplot3d.inverse_transform)
        return rows[0], rows[1], rows[2]
    vecr = np.dot(invM, vec)
    if vecr.shape == (4,):
        vecr = vecr.reshape((4, 1))
    if (type(vecr) is np.ma.MaskedArray and vecr.ndim == 2
            and vecr.shape[0] == 4 and vecr.shape[1] > 1 and vecr.dtype.kind == "f"):
        _divide_masked_points(vecr)
    else:
        for i in range(vecr.shape[1]):
            if vecr[3][i] != 0:
                vecr[:, i] = vecr[:, i] / vecr[3][i]
    return vecr[0], vecr[1], vecr[2]


def proj_transform(xs, ys, zs, M):
    """
    Transform the points by the projection matrix *M*.
    """
    vec = _vec_pad_ones(xs, ys, zs)
    ts = _projected_rows(vec, M)
    if np.ma.isMA(vec):
        ts = np.ma.array(ts, mask=vec.mask)
    return ts[0], ts[1], ts[2]


@_api.deprecated("3.10")
def proj_transform_clip(xs, ys, zs, M):
    vec = _vec_pad_ones(xs, ys, zs)
    txs, tys, tzs = _projected_rows(vec, M)
    tis = np.ones(txs.shape, dtype=bool)
    for row in vec[:3]:
        if np.ma.isMA(row):
            tis = tis & ~row.mask
    return (np.ma.masked_array(txs, ~tis), np.ma.masked_array(tys, ~tis),
            np.ma.masked_array(tzs, ~tis), tis)


def _apply_scale_transforms(xs, ys, zs, axes):
    """The coordinates through the scales of the three axes of *axes*
    (log, symlog, ...), masked where any of them is (matplotlib 3.11.2's,
    under the Matplotlib License)."""
    def transform_coord(coord, axis):
        coord = np.asanyarray(coord)
        data = np.ma.getdata(coord).ravel()
        return axis.get_transform().transform(data).reshape(coord.shape)

    xs_scaled = transform_coord(xs, axes.xaxis)
    ys_scaled = transform_coord(ys, axes.yaxis)
    zs_scaled = transform_coord(zs, axes.zaxis)
    masks = [np.ma.getmask(a) for a in [xs, ys, zs]]
    if any(m is not np.ma.nomask for m in masks):
        combined = np.ma.mask_or(np.ma.mask_or(masks[0], masks[1]), masks[2])
        xs_scaled = np.ma.array(xs_scaled, mask=combined)
        ys_scaled = np.ma.array(ys_scaled, mask=combined)
        zs_scaled = np.ma.array(zs_scaled, mask=combined)
    return xs_scaled, ys_scaled, zs_scaled


def _proj_transform_vec_clip(vec, M, focal_length):
    """The padded points *vec* through *M*, masked where a perspective of
    *focal_length* leaves them outside the view, and which are inside
    (matplotlib 3.11.2's, under the Matplotlib License)."""
    txs, tys, tzs = _projected_rows(vec, M)
    if np.isinf(focal_length):
        # An orthographic projection clips nothing.
        tis = np.ones(txs.shape, dtype=bool)
    else:
        tis = (-1 <= txs) & (txs <= 1) & (-1 <= tys) & (tys <= 1) & (tzs <= 0)
    for row in vec[:3]:
        if np.ma.isMA(row):
            tis = tis & ~row.mask
    return (np.ma.masked_array(txs, ~tis), np.ma.masked_array(tys, ~tis),
            np.ma.masked_array(tzs, ~tis), tis)


def _scale_proj_transform_clip(xs, ys, zs, axes):
    """The points through the scales of *axes* and its projection matrix
    of the last draw, with what its view clips (matplotlib 3.11.2's, under
    the Matplotlib License)."""
    xs, ys, zs = _apply_scale_transforms(xs, ys, zs, axes)
    vec = _vec_pad_ones(xs, ys, zs)
    return _proj_transform_vec_clip(vec, axes.M, axes._focal_length)


def _proj_trans_points(points, M):
    """The *points* (rows of x, y, z) projected by *M* (matplotlib 3.11.2's,
    under the Matplotlib License)."""
    points = np.asanyarray(points)
    xs, ys, zs = points[:, 0], points[:, 1], points[:, 2]
    return proj_transform(xs, ys, zs, M)
