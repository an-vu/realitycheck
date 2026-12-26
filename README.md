# Reality Check

A tool designed to diagnose and optimize 3D models for AR compatibility on Apple devices. Reality Check will analyze `.usdz` files, give feedback on model performance, and suggest fixes based on device specifications.

This project is in the research stage. The features below are planned.

## Features

- **Model Analysis**: Detects issues like high polygon count, large texture sizes, and inefficient compression.

- **Device Compatibility Check**: Identifies whether a model will work on specific iPhone models.

- **Optimization Suggestions**: Recommends adjustments for better AR performance.

- **Automated Troubleshooting**: Flags common issues that prevent models from displaying in AR.

- **More File Formats (Future Scope)**: Adds support for `.fbx`, `.obj`, `.glb` and `.gltf` files.

- **Machine Learning Integration (Future Scope)**: Leverages AI to improve optimization recommendations over time.

## Read a USDZ File

`read_usdz.py` is the first working part. It reads a `.usdz` file directly with OpenUSD, without opening Blender, and lists its meshes, triangles, materials, textures and estimated texture memory.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python read_usdz.py model.usdz
```

Add `--json` to get the full report as data.
