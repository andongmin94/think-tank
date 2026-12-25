/* The hot loop from _three_body._Hamiltonian.column. Keep the Python
   evaluation order. Build without reassociation or fused multiply-add. */
#define Py_LIMITED_API 0x030b0000
#include <Python.h>
#include <math.h>

static PyObject *column(PyObject *module, PyObject *args) {
    PyObject *rows, *images, *sp, *hp;
    double scale, w1, w2, w3, i1, l1, s1, i2, l2, s2, i3, l3, s3;
    double image[6][3];
    (void)module;
    if (!PyArg_ParseTuple(args, "O!O!dddd(ddd)(ddd)(ddd):column",
                          &PyList_Type, &rows, &PyList_Type, &images,
                          &scale, &w1, &w2, &w3, &i1, &l1, &s1,
                          &i2, &l2, &s2, &i3, &l3, &s3))
        return NULL;
    const Py_ssize_t count = PyList_Size(images), nrows = PyList_Size(rows);
    if (count < 1 || count > 6) {
        PyErr_SetString(PyExc_ValueError, "expected one to six symmetry images");
        return NULL;
    }
    for (Py_ssize_t j = 0; j < count; j++) {
        PyObject *tuple = PyList_GetItem(images, j);
        if (!tuple || !PyArg_ParseTuple(tuple, "ddd", &image[j][0], &image[j][1], &image[j][2]))
            return NULL;
    }
    sp = PyList_New(nrows);
    if (!sp) return NULL;
    hp = PyList_New(nrows);
    if (!hp) {
        Py_DECREF(sp);
        return NULL;
    }
    for (Py_ssize_t k = 0; k < nrows; k++) {
        double a, b, c, n, w, overlap = 0., energy = 0.;
        PyObject *row = PyList_GetItem(rows, k), *unused;
        if (!row || !PyArg_ParseTuple(row, "(ddddd)O", &a, &b, &c, &n, &w, &unused))
            goto fail;
        for (Py_ssize_t j = 0; j < count; j++) {
            const double x = image[j][0], y = image[j][1], z = image[j][2];
            const double p = a + x, q = b + y, r = c + z;
            const double u = q + r, v = p + r, t = p + q;
            const double det = q * r + p * u;
            const double s = 1. / (det * sqrt(det));
            const double f = u / det, g = v / det, h = t / det;
            double value = (w1 * (a * x * u + b * y * v + (a * y + b * x) * r)
                          + w2 * (a * x * u + c * z * t + (a * z + c * x) * q)
                          + w3 * (b * y * v + c * z * t + (b * z + c * y) * p)) / det;
            const double f1 = sqrt(f), g1 = sqrt(g), h1 = sqrt(h);
            value += i1 / f1 + l1 * f1 + s1 * f + i2 / g1 + l2 * g1 + s2 * g + i3 / h1 + l3 * h1 + s3 * h;
            overlap += s;
            energy += s * value;
        }
        overlap = scale * n * w * overlap;
        energy = scale * n * w * energy;
        if (!isfinite(overlap) || !isfinite(energy)) {
            PyErr_SetString(PyExc_ArithmeticError, "non-finite three-body matrix element");
            goto fail;
        }
        PyObject *elem = PyFloat_FromDouble(overlap);
        if (!elem || PyList_SetItem(sp, k, elem) < 0) goto fail;
        elem = PyFloat_FromDouble(energy);
        if (!elem || PyList_SetItem(hp, k, elem) < 0) goto fail;
    }
    return Py_BuildValue("NN", sp, hp);
fail:
    Py_DECREF(sp);
    Py_DECREF(hp);
    return NULL;
}

static PyMethodDef methods[] = {
    {"column", column, METH_VARARGS, "Return one overlap and Hamiltonian column."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef mod = {
    PyModuleDef_HEAD_INIT, "_tt3", NULL, -1, methods
};

PyMODINIT_FUNC PyInit__tt3(void) {
    return PyModule_Create(&mod);
}
