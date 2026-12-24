#include "admesh/admesh.hpp"

#include <stdexcept>

namespace admesh {

Domain load_domain(const std::filesystem::path&) {
    throw std::logic_error("admesh::load_domain is not implemented; use the Python package");
}

}
