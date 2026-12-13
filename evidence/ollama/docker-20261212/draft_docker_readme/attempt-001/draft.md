# KAI Container Image: Build and Run Instructions

## What is in the Image

The KAI container image `kai-verifier` includes:
- The KAI HTTP service, running on port 8000.
- Two worker rootfs images (`rootfs-m0-v1` and `rootfs-m2-v1`), which are used for verification runs.
- The service maintains its existing isolation: each verification run uses `unshare` + `pivot_root` into a read-only worker rootfs.

## Build

To build the KAI container image, follow these steps:

1. **Prepare the Build Context:**
   - Ensure you have the four pinned inputs in a directory (`kai-build`):
     - `ubuntu-noble-oci-amd64-root.tar.gz`
     - `openjml-ubuntu-24.04-21.0.30.zip`
     - `uv-x86_64-unknown-linux-gnu.tar.gz`
     - `opa_linux_amd64_static`

2. **Run the Docker Build Command:**
   ```bash
   docker build --build-context kai-build=<dir with the four pinned inputs> -t kai-verifier:dev .
   ```
   - Replace `<dir with the four pinned inputs>` with the path to your `kai-build` directory.
   - The build process will download CPython 3.12.8 and wheels, so network access is required.

3. **Build Artifacts:**
   - `BUILD-DIGESTS.json`: Contains the built, locked, and match status for each rootfs image.
   - `KAI_REQUIRE_LOCKED_DIGEST`: An environment variable that, when set to `1`, will cause the build to exit with code `3` if any image does not match its locked digest.

## Run

To run the KAI container, use the following command:

