#include "admesh/admesh.hpp"

#include <stdexcept>

namespace admesh {

Mesh read_fort14(const std::filesystem::path&) {
    throw std::logic_error("admesh::read_fort14 is not implemented; use the Python package");
}

void write_fort14(const Mesh&, const std::filesystem::path&) {
    throw std::logic_error("admesh::write_fort14 is not implemented; use the Python package");
}

}
