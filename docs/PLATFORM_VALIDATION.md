# Cross-Platform Installation Validation

> **Honesty Standard:** We clearly distinguish between **locally verified on real hardware** vs. **automated CI matrix checks**.

| Platform | Verification Status | Evidence / Notes |
|---|---|---|
| **Windows 11 (AMD64 · RTX 3050 4 GB)** | **Verified Locally** | `pytest tests -q` passing, `ruff` 0 errors, `npm --prefix webui run build` passing, `install.ps1` validated, CUDA PyTorch + `instruct-pix2pix` photo editing verified |
| **Ubuntu Linux (x86_64)** | **CI Matrix (`ci.yml`)** | Automated `pytest` + `ruff` + `tsc --noEmit` + Vite build via `.github/workflows/ci.yml` (`ubuntu-latest`); GPU/ROCm not tested on physical Linux host |
| **macOS (arm64 / x86_64)** | **CI Matrix (`ci.yml`)** | Automated `pytest` via `.github/workflows/ci.yml` (`macos-latest`); Apple Silicon Metal runtime not tested on physical Mac host |

If you install Thomas Agent on Linux or macOS, please share your `thomas-agent doctor` output in a GitHub Issue so we can expand real-hardware verification!
