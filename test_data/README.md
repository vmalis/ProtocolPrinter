# Test Data

Run:

```bash
python scripts/generate_test_data.py
```

This creates `test_data/synthetic_mri/`, a compact generated MR study with
T1-weighted, T2-weighted, and diffusion-like series. The synthetic files contain
simple generated images and no real protected health information.

Other folders in `test_data/`, if present locally, are not required by the test
suite and are not modified by the generator.
