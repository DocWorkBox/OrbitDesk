#!/usr/bin/env python3
"""Validate the local GLB, its texture coordinates and its editing contract."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image


def require(test, description):
    if not test:
        raise ValueError(description)


def read_document(path):
    data = path.read_bytes()
    magic, version, length, size, tag = struct.unpack_from("<4sIIII", data)
    require((magic, version, length, tag) == (b"glTF", 2, len(data), 0x4E4F534A), "GLB header")
    meta = json.loads(data[20:20 + size])
    n, tag = struct.unpack_from("<II", data, 20 + size)
    payload = memoryview(data)[28 + size:]
    require(tag == 0x004E4942 and len(payload) == n, "binary chunk")
    require(meta["buffers"] == [{"byteLength": n}], "single, self-contained GLB buffer")
    return meta, payload, hashlib.sha256(data).hexdigest()


def verify(path):
    meta, payload, digest = read_document(path)

    def view(index):
        record = meta["bufferViews"][index]
        start = record.get("byteOffset", 0)
        end = start + record["byteLength"]
        require(0 <= start < end <= len(payload) and start % 4 == 0, "misaligned or truncated view")
        return payload[start:end]

    def array(index):
        a = meta["accessors"][index]
        types = {5123: "<u2", 5125: "<u4", 5126: "<f4"}
        components = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
        v = np.frombuffer(view(a["bufferView"]), dtype=types[a["componentType"]])
        v = v.reshape(a["count"], components[a["type"]])
        require(np.isfinite(v).all(), "non-finite attribute")
        for key, op in (("min", np.min), ("max", np.max)):
            if key in a:
                require(np.allclose(a[key], op(v, axis=0)), "attribute bounds")
        return v

    for img in meta["images"]:
        require("uri" not in img and img["mimeType"] == "image/png", "external image")
        with Image.open(io.BytesIO(view(img["bufferView"]))) as image:
            image.verify()
    nodes = {node["name"]: node for node in meta["nodes"]}
    require(len(nodes) == len(meta["nodes"]), "duplicate node name")
    children = {
        name: {meta["nodes"][i]["name"] for i in node.get("children", [])}
        for name, node in nodes.items()
    }
    require(children["OrbitDesk"] == {"Head", "Base"}, "root hierarchy")
    require({"Display", "VisorPivot", "PivotCapL", "PivotCapR"} <= children["Head"], "head assembly")
    require({"Visor", "RolledOpticalEdge", "AxleBores", "PivotWasherL", "PivotWasherR"}
            <= children["VisorPivot"], "paired visor joints")
    require(np.allclose(nodes["Head"]["translation"], [0, 428 * .092 / 652, 0]), "hinge axis")

    materials = {m["name"]: m for m in meta["materials"]}
    require({"HelmetPaint", "BodyPaint", "RacingStripe", "Display"} <= materials.keys(), "finish palette")
    require(materials["VisorGlass"]["alphaMode"] == "BLEND", "visor transparency")
    triangles = 0
    for mesh in meta["meshes"]:
        name = mesh["name"]
        for primitive in mesh["primitives"]:
            attr = {key: array(i) for key, i in primitive["attributes"].items()}
            pos = attr["POSITION"]
            normals = attr["NORMAL"]
            require(len(pos) == len(normals), name + " vertex count")
            require(np.allclose(np.linalg.norm(normals, axis=1), 1, atol=2.e-5), name + " normals")
            indices = array(primitive["indices"]).reshape(-1, 3)
            require(indices.max() < len(pos), name + " indices")
            triangles += len(indices)
            # Test in batches to bound memory even for a dense textile surface.
            for start in range(0, len(indices), 65536):
                ids = indices[start:start + 65536]
                faces = pos[ids]
                n = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
                winding = np.einsum("ij,ij->i", n, normals[ids].mean(axis=1))
                require(np.all(winding > 0), name + " degenerate or reversed faces")
            mat = meta["materials"][primitive["material"]]
            if "normalTexture" in mat or "baseColorTexture" in mat["pbrMetallicRoughness"]:
                require(len(attr["TEXCOORD_0"]) == len(pos), name + " texture coordinates")
            if name == "Display":
                x, y = (pos[:, :2] / (.092 / 652)).T
                expected = np.column_stack((.5 + x / 292.5, .5 - (y - 8.5) / 121))
                require(np.allclose(attr["TEXCOORD_0"], expected, atol=1.e-6), "display orientation")
            if name == "RubberFeet":
                require(abs(pos[:, 1].min()) < 1.e-7, "ground clearance")

    for clip in meta.get("animations", []):
        channel = clip["channels"][0]
        target = channel["target"]
        require(meta["nodes"][target["node"]]["name"] == "VisorPivot", "animation target")
        require(target["path"] == "rotation", "animation transform")
        sampler = clip["samplers"][channel["sampler"]]
        times = array(sampler["input"]).ravel()
        q = array(sampler["output"])
        require(np.all(np.diff(times) > 0) and len(q) == len(times), "animation timing")
        require(np.allclose(np.linalg.norm(q, axis=1), 1, atol=1.e-6), "unit quaternion")
        require(np.allclose(q[:, 1:3], 0), "animation axis")
        angles = 2 * np.arctan2(q[:, 0], q[:, 3])
        require(np.allclose([angles[0], angles.max(), angles[-1]], [0, np.pi / 2, 0]), "visor travel")
    print(f"{path.name}  /  {len(meta['meshes'])} meshes  /  {triangles:,} tris  /  {len(meta['images'])} PNGs")
    print(f"SHA-256  {digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="*")
    args = parser.parse_args()
    for source in args.files or [Path(__file__).with_name("OrbitDesk.glb")]:
        verify(source)

