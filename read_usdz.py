"""Read a USDZ file and report the details that may affect performance.

Usage:
    python read_usdz.py model.usdz
    python read_usdz.py model.usdz --json
"""

import argparse
import io
import json
import os
import sys
import zipfile

from PIL import Image
from pxr import Usd, UsdGeom, UsdShade

IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".exr", ".avif")
MB = 1024 * 1024

# Large textures are expected here, so turn off Pillow's size warning.
Image.MAX_IMAGE_PIXELS = None

# The default traversal skips scenes that are not showing when the file opens.
EVERY_SCENE = Usd.PrimIsActive & Usd.PrimIsLoaded & ~Usd.PrimIsAbstract


def find_images(package, prefix=""):
    """Yield every image in a USDZ, including ones in USDZ files packed inside it."""
    for info in package.infolist():
        name = prefix + info.filename
        if info.filename.lower().endswith(".usdz"):
            with zipfile.ZipFile(io.BytesIO(package.read(info))) as nested:
                yield from find_images(nested, name + "/")
        elif info.filename.lower().endswith(IMAGE_TYPES):
            yield name, package.read(info)


def read_textures(path):
    """List every image with its size on disk and its estimated size in memory."""
    textures = []
    with zipfile.ZipFile(path) as package:
        for name, data in find_images(package):
            width = height = None
            try:
                with Image.open(io.BytesIO(data)) as image:
                    width, height = image.size
            except OSError:
                pass  # Size stays unknown and is reported that way.
            # Uncompressed RGBA, plus a third more for mipmaps.
            memory = width * height * 4 * 4 / 3 / MB if width else None
            textures.append({
                "name": name,
                "width": width,
                "height": height,
                "file_mb": round(len(data) / MB, 2),
                "memory_mb": round(memory, 2) if memory else None,
            })
    return sorted(textures, key=lambda t: t["memory_mb"] or 0, reverse=True)


def read_scene(path):
    """Count what is in the file. Instanced meshes count every time they appear.

    Reality Composer files can hold several scenes. Only the opening scene is
    "defined" in USD terms, so the others are included here on purpose.
    """
    stage = Usd.Stage.Open(path)
    if not stage:
        raise ValueError(f"OpenUSD could not open {path}")

    meshes = []
    materials = set()
    used_materials = set()
    # USD often stores one object as two nodes: its position and its mesh.
    nodes = 0
    animated = 0
    point_instancers = 0

    for prim in stage.Traverse(Usd.TraverseInstanceProxies(EVERY_SCENE)):
        if prim.IsA(UsdShade.Material):
            source = prim.GetPrimInPrototype() if prim.IsInstanceProxy() else prim
            materials.add(str(source.GetPath()))
        if prim.IsA(UsdGeom.PointInstancer):
            point_instancers += 1
        if prim.IsA(UsdGeom.Xformable):
            nodes += 1
        if any(a.GetNumTimeSamples() > 1 for a in prim.GetAttributes()):
            animated += 1
        if prim.IsA(UsdGeom.Mesh) or prim.IsA(UsdGeom.Subset):
            material, _ = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()
            if material:
                target = material.GetPrim()
                source = target.GetPrimInPrototype() if target.IsInstanceProxy() else target
                used_materials.add(str(source.GetPath()))
        if prim.IsA(UsdGeom.Mesh):
            mesh = UsdGeom.Mesh(prim)
            when = Usd.TimeCode.EarliestTime()
            faces = mesh.GetFaceVertexCountsAttr().Get(when) or []
            points = mesh.GetPointsAttr().Get(when) or []
            meshes.append({
                "name": str(prim.GetPath()),
                "vertices": len(points),
                "faces": len(faces),
                # A face with n corners splits into n - 2 triangles.
                "triangles": sum(max(n - 2, 0) for n in faces),
                "in_opening_scene": prim.IsDefined(),
            })

    meshes.sort(key=lambda m: m["triangles"], reverse=True)
    return {
        "nodes": nodes,
        "meshes": len(meshes),
        "vertices": sum(m["vertices"] for m in meshes),
        "faces": sum(m["faces"] for m in meshes),
        "triangles": sum(m["triangles"] for m in meshes),
        "opening_triangles": sum(m["triangles"] for m in meshes if m["in_opening_scene"]),
        "materials": len(materials),
        "used_materials": len(used_materials),
        "animated_prims": animated,
        "point_instancers": point_instancers,
        "mesh_list": meshes,
    }


def read_usdz(path):
    textures = read_textures(path)
    report = {
        "file": os.path.basename(path),
        "file_mb": round(os.path.getsize(path) / MB, 2),
    }
    report.update(read_scene(path))
    report["textures"] = len(textures)
    report["texture_memory_mb"] = round(sum(t["memory_mb"] or 0 for t in textures), 2)
    report["unreadable_textures"] = [t["name"] for t in textures if t["width"] is None]
    report["texture_list"] = textures
    return report


def print_report(report, top=10):
    print(f"{report['file']} ({report['file_mb']:,} MB)\n")
    for label, key in (
        ("Scene nodes", "nodes"), ("Meshes", "meshes"), ("Vertices", "vertices"),
        ("Faces", "faces"), ("Triangles", "triangles"), ("Materials", "materials"),
        ("Used materials", "used_materials"), ("Animated prims", "animated_prims"),
        ("Textures", "textures"),
    ):
        print(f"{label + ':':<18}{report[key]:,}")
    print(f"{'Texture memory:':<18}{report['texture_memory_mb']:,} MB (estimate, uncompressed)")

    if report["opening_triangles"] != report["triangles"]:
        print(f"\nOnly {report['opening_triangles']:,} triangles are in the opening scene. "
              "The rest are in other scenes.")
    if report["point_instancers"]:
        print("\nWarning: this file uses point instancers. Their copies are not counted.")
    if report["unreadable_textures"]:
        print("\nWarning: texture memory leaves these out because their size could not be read:")
        for name in report["unreadable_textures"]:
            print(f"  {name}")

    print("\nHeaviest meshes")
    for mesh in report["mesh_list"][:top]:
        print(f"  {mesh['triangles']:>10,} tris  {mesh['name']}")
    print("\nLargest textures")
    for texture in report["texture_list"][:top]:
        size = f"{texture['width']}x{texture['height']}" if texture["width"] else "unknown"
        print(f"  {size:>11}  {texture['file_mb']:>7} MB  {texture['name']}")


def main():
    parser = argparse.ArgumentParser(description="Report what is inside a USDZ file.")
    parser.add_argument("file", help="path to a .usdz file")
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args()

    if not zipfile.is_zipfile(args.file):
        sys.exit(f"Not a USDZ file: {args.file}")
    report = read_usdz(args.file)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)


if __name__ == "__main__":
    main()
