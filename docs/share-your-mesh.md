# Share your mesh

[Valence](https://valence-one.vercel.app) is a collection of meshes for testing mesh tools. You can add yours. Triangles, quads or both, any size, any region and any generator are welcome, for example QuADMESH, SMS or OceanMesh2D. An ADCIRC fort.14 file is best; other formats are welcome too.

Remove anything confidential from the title line of the file first.

## What to send

Fill in the [GitHub form](https://github.com/domattioli/ADMESH/issues/new?template=share_mesh.yml). It makes a public issue and asks for:

1. The file, as a .zip. For a large file, paste a download link instead.
2. A license: CC-BY-4.0, CC0-1.0, ODbL-1.0, or other.
3. The tool that generated the mesh.
4. A short description: region, purpose, and resolution.
5. Your consent. Confirm that you have the right to share the mesh and that it may be redistributed under the license you chose.

For questions, open an issue in this repository.

## Turn off the share hint

ADMESH prints one line to stderr after it writes the first fort.14 in a process. To turn it off, set the environment variable `ADMESH_NO_SHARE_HINT` to any non-empty value.
