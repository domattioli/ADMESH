// Compiled truss force step for distmesh, with its pybind11 binding.
//
// Contract: the result is bit-identical to the inline NumPy step in
// admesh/_stages/distmesh.py, so a mesh does not depend on whether this
// extension was built. distmesh retriangulates on a movement threshold, so a
// difference in the last bit of one node can grow into a different mesh.
// tests/test_cpp_parity.py checks the contract. To keep it:
//   - Evaluate every expression in the order NumPy does.
//   - Leave global sums to NumPy, whose summation is pairwise. A running sum
//     rounds differently.
//   - Do not let the compiler fuse a*b + c into one rounding. setup.py and
//     CMakeLists.txt pass -ffp-contract=off to GCC and Clang (arm64 fuses by
//     default); the pragma below does the same for MSVC. Never use -ffast-math.

#include <pybind11/pybind11.h>
#include <pybind11/numpy.h>
#include <cmath>
#include <cstdint>
#include <vector>

#ifdef _MSC_VER
#pragma fp_contract(off)
#endif

namespace py = pybind11;

namespace {

using DoubleArray = py::array_t<double, py::array::c_style | py::array::forcecast>;
using IndexArray = py::array_t<int64_t, py::array::c_style | py::array::forcecast>;

// Add the force of every bar to Ftot, an (N, 2) row-major buffer.
void add_truss_forces(const double* p, py::ssize_t N, const int64_t* bars,
                      py::ssize_t M, const py::array& h, double Fscale,
                      double* Ftot) {
    std::vector<double> fx(M), fy(M), L(M);
    for (py::ssize_t i = 0; i < M; ++i) {
        const int64_t a = bars[2 * i], b = bars[2 * i + 1];
        if (a < 0 || a >= N || b < 0 || b >= N) {
            throw py::index_error("bars must hold node indices in [0, N)");
        }
        fx[i] = p[2 * a] - p[2 * b];
        fy[i] = p[2 * a + 1] - p[2 * b + 1];
    }

    py::array_t<double> L2_np(M);
    double* L2 = L2_np.mutable_data();
    for (py::ssize_t i = 0; i < M; ++i) {
        L[i] = std::sqrt(fx[i] * fx[i] + fy[i] * fy[i]);
        L2[i] = L[i] * L[i];
    }

    // L0 = h * Fscale * sqrt(sum(L^2) / sum(h^2)), computed by NumPy itself so
    // that the summation and the dtype rules (a float32 h) are the same.
    const py::object ratio = L2_np.attr("sum")() / (h * h).attr("sum")();
    const py::object root = py::module_::import("numpy").attr("sqrt")(ratio);
    const DoubleArray L0_np(h * py::float_(Fscale) * root);
    const double* L0 = L0_np.data();

    for (py::ssize_t i = 0; i < M; ++i) {
        const double d = L0[i] - L[i];
        const double F = d <= 0.0 ? 0.0 : d;  // NaN passes through, as in np.maximum
        const double s = F / L[i];
        fx[i] = L[i] > 0.0 ? s * fx[i] : 0.0;
        fy[i] = L[i] > 0.0 ? s * fy[i] : 0.0;
    }

    // Two passes, like the two np.add.at calls: every "+" first, then every "-".
    for (py::ssize_t i = 0; i < M; ++i) {
        Ftot[2 * bars[2 * i]] += fx[i];
        Ftot[2 * bars[2 * i] + 1] += fy[i];
    }
    for (py::ssize_t i = 0; i < M; ++i) {
        Ftot[2 * bars[2 * i + 1]] -= fx[i];
        Ftot[2 * bars[2 * i + 1] + 1] -= fy[i];
    }
}

py::array_t<double> distmesh2d_step(const DoubleArray& p_np, const IndexArray& bars_np,
                                    const py::array& h_np, double Fscale,
                                    double deltat, py::ssize_t nfix) {
    if (p_np.ndim() != 2 || p_np.shape(1) != 2) {
        throw py::value_error("p_in must have shape (N, 2)");
    }
    if (bars_np.ndim() != 2 || bars_np.shape(1) != 2) {
        throw py::value_error("bars must have shape (M, 2)");
    }
    const py::ssize_t N = p_np.shape(0), M = bars_np.shape(0);
    if (h_np.ndim() != 1 || h_np.shape(0) != M) {
        throw py::value_error("h_bars must have shape (M,), one length per bar");
    }

    const double* p = p_np.data();
    py::array_t<double> out_np({N, py::ssize_t{2}});
    double* out = out_np.mutable_data();  // holds Ftot until the Euler update

    for (py::ssize_t k = 0; k < 2 * N; ++k) out[k] = 0.0;
    if (M > 0) add_truss_forces(p, N, bars_np.data(), M, h_np, Fscale, out);
    for (py::ssize_t k = 0; k < 2 * nfix && k < 2 * N; ++k) out[k] = 0.0;
    for (py::ssize_t k = 0; k < 2 * N; ++k) out[k] = p[k] + deltat * out[k];
    return out_np;
}

}  // namespace

PYBIND11_MODULE(_distmesh_cpp, m) {
    m.doc() = "ADMESH compiled distmesh2d force-balance step";

    m.def("distmesh2d_step", &distmesh2d_step,
    "Compute one distmesh2d force-balance step (MATLAB-faithful element-wise L0).\n"
    "\n"
    "Bit-identical to the inline NumPy step in admesh._stages.distmesh.\n"
    "\n"
    "Parameters\n"
    "----------\n"
    "p_in   : (N,2) float64 — node positions\n"
    "bars   : (M,2) int64   — edge indices (0-based, each in [0, N))\n"
    "h_bars : (M,)  float   — desired edge lengths\n"
    "Fscale : float — pressure scale factor (MATLAB default 1.15)\n"
    "deltat : float — Euler time step       (MATLAB default 0.3)\n"
    "nfix   : int   — number of pinned nodes at start of p\n"
    "\n"
    "Returns\n"
    "-------\n"
    "(N,2) float64 array — updated node positions (always a new array)\n"
    "\n"
    "Raises\n"
    "------\n"
    "IndexError if a bar index is outside [0, N); ValueError on a wrong shape.",
    py::arg("p_in"), py::arg("bars"), py::arg("h_bars"),
    py::arg("Fscale"), py::arg("deltat"), py::arg("nfix"));
}
