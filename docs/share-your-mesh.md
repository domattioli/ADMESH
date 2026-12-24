# Share your mesh

Valence is a collection of ADCIRC fort.14 meshes for testing mesh tools. You can add yours. Meshes of any size and region are welcome, from any generator, including QuADMESH, SMS and OceanMesh2D.

Remove anything confidential from the title line of the file first.

## Upload to Valence

Open [valence-one.vercel.app/upload](https://valence-one.vercel.app/upload), sign in with GitHub and upload your fort.14 file.

## Large files and other formats

Use the [GitHub form](https://github.com/domattioli/ADMESH/issues/new?template=share_mesh.yml) for a large file or a file that is not a fort.14. It is a public issue and asks for:

1. The file, as a .zip. For a large file, paste a download link instead.
2. A license: CC-BY-4.0, CC0-1.0, ODbL-1.0, or other.
3. The tool that generated the mesh.
4. A short description: region, purpose, and resolution.
5. Your consent. Confirm that you have the right to share the mesh and that it may be redistributed under the license you chose.

For questions, open an issue in this repository.

## Turn off the share hint

ADMESH prints one line to stderr after it writes the first fort.14 in a process. To turn it off, set the environment variable `ADMESH_NO_SHARE_HINT` to any non-empty value.
