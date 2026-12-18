"""Generate a rigged, morph-target, multi-clip glTF 2.0 (.glb) 3D waiter model
modeled after the DishCheck AI Waiter reference sheet.

Produces public/models/waiter.glb with:
- 21-bone humanoid skeleton (Hips, Spine, Chest, Neck, Head, Jaw, Eyelids,
  Left/Right Shoulder -> UpperArm -> Forearm -> Hand, Thigh -> Shin -> Foot)
- Facial Morph Targets (POSITION deltas) on the mesh:
  mouthOpen, mouthSmile, eyesClosed, browThink, browSurprise
- 8 embedded glTF AnimationClips for THREE.AnimationMixer:
  IDLE, GREETING, LISTENING, THINKING, SPEAKING, EXPLAINING, POINTING, GOODBYE
- Reference-matched appearance: wavy dark brown hair, white formal shirt,
  black waistcoat with gold DishCheck badge, black bow tie, white serving
  towel draped over left forearm, black formal trousers, polished shoes.
"""
from __future__ import annotations

import json
import math
import struct
from pathlib import Path


def _mat4_inv_translate(x: float, y: float, z: float) -> list[float]:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        -x, -y, -z, 1.0,
    ]


def _euler_to_quat(rx: float, ry: float, rz: float) -> list[float]:
    """Convert XYZ Euler radians to glTF [x, y, z, w] quaternion."""
    cx, sx = math.cos(rx * 0.5), math.sin(rx * 0.5)
    cy, sy = math.cos(ry * 0.5), math.sin(ry * 0.5)
    cz, sz = math.cos(rz * 0.5), math.sin(rz * 0.5)
    return [
        round(sx * cy * cz + cx * sy * sz, 5),
        round(cx * sy * cz - sx * cy * sz, 5),
        round(cx * cy * sz + sx * sy * cz, 5),
        round(cx * cy * cz - sx * sy * sz, 5),
    ]


class MeshBuilder:
    def __init__(self) -> None:
        self.positions: list[tuple[float, float, float]] = []
        self.normals: list[tuple[float, float, float]] = []
        self.joints: list[tuple[int, int, int, int]] = []
        self.weights: list[tuple[float, float, float, float]] = []
        self.tags: list[str] = []  # Semantic tag per vertex for morph targets
        self.primitives: list[tuple[int, list[int]]] = []

    def _add_vertex(
        self,
        pos: tuple[float, float, float],
        norm: tuple[float, float, float],
        joint: int,
        tag: str = "body",
    ) -> int:
        idx = len(self.positions)
        self.positions.append(pos)
        ln = math.sqrt(norm[0] ** 2 + norm[1] ** 2 + norm[2] ** 2) or 1.0
        self.normals.append((norm[0] / ln, norm[1] / ln, norm[2] / ln))
        self.joints.append((joint, 0, 0, 0))
        self.weights.append((1.0, 0.0, 0.0, 0.0))
        self.tags.append(tag)
        return idx

    def add_box(
        self,
        center: tuple[float, float, float],
        size: tuple[float, float, float],
        joint: int,
        mat_idx: int,
        tag: str = "body",
    ) -> None:
        cx, cy, cz = center
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        faces = [
            ((0, 0, 1), [(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]),
            ((0, 0, -1), [(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)]),
            ((1, 0, 0), [(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)]),
            ((-1, 0, 0), [(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)]),
            ((0, 1, 0), [(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)]),
            ((0, -1, 0), [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)]),
        ]
        inds: list[int] = []
        for n, corners in faces:
            base = len(self.positions)
            for dx, dy, dz in corners:
                self._add_vertex((cx + dx, cy + dy, cz + dz), n, joint, tag)
            inds.extend([base, base + 1, base + 2, base, base + 2, base + 3])
        self._append_prim(mat_idx, inds)

    def add_cylinder(
        self,
        center: tuple[float, float, float],
        r_bottom: float,
        r_top: float,
        height: float,
        joint: int,
        mat_idx: int,
        segs: int = 16,
        tag: str = "body",
    ) -> None:
        cx, cy, cz = center
        hy = height * 0.5
        inds: list[int] = []
        ring_bot: list[int] = []
        ring_top: list[int] = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ca, sa = math.cos(a), math.sin(a)
            ring_bot.append(self._add_vertex((cx + r_bottom * ca, cy - hy, cz + r_bottom * sa), (ca, 0.15, sa), joint, tag))
            ring_top.append(self._add_vertex((cx + r_top * ca, cy + hy, cz + r_top * sa), (ca, 0.15, sa), joint, tag))
        for i in range(segs):
            ni = (i + 1) % segs
            b0, b1 = ring_bot[i], ring_bot[ni]
            t0, t1 = ring_top[i], ring_top[ni]
            inds.extend([b0, b1, t1, b0, t1, t0])
        c_top = self._add_vertex((cx, cy + hy, cz), (0, 1, 0), joint, tag)
        c_bot = self._add_vertex((cx, cy - hy, cz), (0, -1, 0), joint, tag)
        for i in range(segs):
            ni = (i + 1) % segs
            t0 = self._add_vertex(self.positions[ring_top[i]], (0, 1, 0), joint, tag)
            t1 = self._add_vertex(self.positions[ring_top[ni]], (0, 1, 0), joint, tag)
            inds.extend([c_top, t1, t0])
            b0 = self._add_vertex(self.positions[ring_bot[i]], (0, -1, 0), joint, tag)
            b1 = self._add_vertex(self.positions[ring_bot[ni]], (0, -1, 0), joint, tag)
            inds.extend([c_bot, b0, b1])
        self._append_prim(mat_idx, inds)

    def add_ellipsoid(
        self,
        center: tuple[float, float, float],
        radii: tuple[float, float, float],
        joint: int,
        mat_idx: int,
        stacks: int = 10,
        slices: int = 16,
        tag: str = "body",
    ) -> None:
        cx, cy, cz = center
        rx, ry, rz = radii
        inds: list[int] = []
        grid: list[list[int]] = []
        for i in range(stacks + 1):
            phi = math.pi * i / stacks
            sp, cp = math.sin(phi), math.cos(phi)
            row: list[int] = []
            for j in range(slices + 1):
                theta = 2.0 * math.pi * j / slices
                st, ct = math.sin(theta), math.cos(theta)
                nx, ny, nz = sp * ct, cp, sp * st
                row.append(self._add_vertex((cx + rx * nx, cy + ry * ny, cz + rz * nz), (nx, ny, nz), joint, tag))
            grid.append(row)
        for i in range(stacks):
            for j in range(slices):
                a = grid[i][j]
                b = grid[i + 1][j]
                c = grid[i + 1][j + 1]
                d = grid[i][j + 1]
                if i != 0:
                    inds.extend([a, d, b])
                if i != stacks - 1:
                    inds.extend([b, d, c])
        self._append_prim(mat_idx, inds)

    def _append_prim(self, mat_idx: int, inds: list[int]) -> None:
        for existing_mat, existing_inds in self.primitives:
            if existing_mat == mat_idx:
                existing_inds.extend(inds)
                return
        self.primitives.append((mat_idx, inds))


def build_waiter_glb(out_path: Path) -> None:
    bones = [
        ("Hips", None, (0.0, 0.90, 0.0)),           # 0
        ("Spine", 0, (0.0, 1.04, 0.0)),             # 1
        ("Chest", 1, (0.0, 1.24, 0.0)),             # 2
        ("Neck", 2, (0.0, 1.46, 0.0)),              # 3
        ("Head", 3, (0.0, 1.58, 0.0)),              # 4
        ("Jaw", 4, (0.0, 1.54, 0.06)),              # 5
        ("Eyelids", 4, (0.0, 1.62, 0.095)),         # 6
        ("LeftShoulder", 2, (0.14, 1.40, 0.0)),     # 7
        ("LeftUpperArm", 7, (0.21, 1.38, 0.0)),     # 8
        ("LeftForearm", 8, (0.23, 1.13, 0.02)),     # 9
        ("LeftHand", 9, (0.23, 0.90, 0.05)),        # 10
        ("RightShoulder", 2, (-0.14, 1.40, 0.0)),   # 11
        ("RightUpperArm", 11, (-0.21, 1.38, 0.0)),  # 12
        ("RightForearm", 12, (-0.23, 1.13, 0.02)),  # 13
        ("RightHand", 13, (-0.23, 0.90, 0.05)),     # 14
        ("LeftThigh", 0, (0.10, 0.88, 0.0)),        # 15
        ("LeftShin", 15, (0.10, 0.48, 0.0)),        # 16
        ("LeftFoot", 16, (0.10, 0.07, 0.03)),       # 17
        ("RightThigh", 0, (-0.10, 0.88, 0.0)),      # 18
        ("RightShin", 18, (-0.10, 0.48, 0.0)),      # 19
        ("RightFoot", 19, (-0.10, 0.07, 0.03)),     # 20
    ]

    # Materials matched to reference sheet:
    # 0: Black waistcoat (#16161b)
    # 1: Crisp white formal shirt & serving towel (#f8fafc)
    # 2: Black bow tie & trim (#09090d)
    # 3: Slim black formal trousers (#121216)
    # 4: Polished black leather shoes (#08080a)
    # 5: Warm skin (#e0a37c)
    # 6: Wavy dark brown hair (#2d1b12)
    # 7: Eye sclera (#ffffff)
    # 8: Warm brown iris/pupil (#3a2214)
    # 9: Mouth/lip (#a85850)
    # 10: Gold DishCheck waistcoat badge (#eab308)
    materials_spec = [
        ("Waistcoat", [0.085, 0.085, 0.105, 1.0], 0.06, 0.72),
        ("WhiteShirt", [0.96, 0.97, 0.99, 1.0], 0.02, 0.62),
        ("BowTie", [0.03, 0.03, 0.04, 1.0], 0.12, 0.42),
        ("Trousers", [0.07, 0.07, 0.09, 1.0], 0.05, 0.76),
        ("LeatherShoes", [0.03, 0.03, 0.04, 1.0], 0.22, 0.20),
        ("Skin", [0.87, 0.64, 0.49, 1.0], 0.02, 0.58),
        ("DarkBrownHair", [0.18, 0.10, 0.06, 1.0], 0.04, 0.62),
        ("EyeWhite", [0.99, 0.99, 1.0, 1.0], 0.0, 0.22),
        ("EyeIris", [0.22, 0.13, 0.08, 1.0], 0.08, 0.16),
        ("MouthInner", [0.64, 0.31, 0.29, 1.0], 0.02, 0.52),
        ("GoldBadge", [0.92, 0.72, 0.18, 1.0], 0.65, 0.25),
    ]

    mb = MeshBuilder()

    # Pelvis, Waist & Waistcoat
    mb.add_cylinder((0.0, 0.91, 0.0), 0.148, 0.140, 0.16, 0, 3)
    mb.add_cylinder((0.0, 1.09, 0.0), 0.142, 0.160, 0.22, 1, 0)
    mb.add_cylinder((0.0, 1.29, 0.0), 0.160, 0.178, 0.24, 2, 0)
    mb.add_ellipsoid((0.15, 1.39, 0.0), (0.065, 0.052, 0.09), 2, 1)
    mb.add_ellipsoid((-0.15, 1.39, 0.0), (0.065, 0.052, 0.09), 2, 1)
    # Crisp white formal shirt V-front + collar
    mb.add_box((0.0, 1.32, 0.092), (0.105, 0.22, 0.085), 2, 1)
    mb.add_cylinder((0.0, 1.44, 0.01), 0.072, 0.068, 0.055, 3, 1)
    # Black bow tie
    mb.add_box((-0.026, 1.425, 0.128), (0.040, 0.022, 0.016), 2, 2)
    mb.add_box((0.026, 1.425, 0.128), (0.040, 0.022, 0.016), 2, 2)
    mb.add_box((0.0, 1.425, 0.130), (0.016, 0.016, 0.018), 2, 2)
    # Gold DishCheck branding badge on left waistcoat chest (ref sheet)
    mb.add_box((0.095, 1.32, 0.136), (0.036, 0.016, 0.010), 2, 10)
    # Waistcoat buttons
    for by in (1.22, 1.15, 1.08):
        mb.add_ellipsoid((0.0, by, 0.162), (0.008, 0.008, 0.006), 1, 2)

    # Neck & Head
    mb.add_cylinder((0.0, 1.49, 0.0), 0.050, 0.046, 0.10, 3, 5)
    mb.add_ellipsoid((0.0, 1.62, 0.01), (0.105, 0.124, 0.110), 4, 5)
    mb.add_ellipsoid((0.0, 1.605, 0.115), (0.015, 0.022, 0.019), 4, 5)
    mb.add_ellipsoid((0.105, 1.615, 0.0), (0.015, 0.027, 0.015), 4, 5)
    mb.add_ellipsoid((-0.105, 1.615, 0.0), (0.015, 0.027, 0.015), 4, 5)

    # Wavy dark brown styled hair (crown, side wave, back taper)
    mb.add_ellipsoid((0.0, 1.70, -0.005), (0.114, 0.075, 0.118), 4, 6)
    mb.add_ellipsoid((-0.03, 1.725, 0.045), (0.088, 0.046, 0.078), 4, 6)
    mb.add_ellipsoid((0.045, 1.69, 0.040), (0.072, 0.040, 0.068), 4, 6)
    mb.add_ellipsoid((0.0, 1.64, -0.058), (0.106, 0.085, 0.065), 4, 6)

    # Expressive eyebrows (tagged for browThink / browSurprise morphs)
    mb.add_box((0.038, 1.656, 0.105), (0.034, 0.009, 0.012), 4, 6, tag="brow_left")
    mb.add_box((-0.038, 1.656, 0.105), (0.034, 0.009, 0.012), 4, 6, tag="brow_right")

    # Large expressive eyes
    mb.add_ellipsoid((0.038, 1.625, 0.098), (0.018, 0.015, 0.014), 4, 7)
    mb.add_ellipsoid((-0.038, 1.625, 0.098), (0.018, 0.015, 0.014), 4, 7)
    mb.add_ellipsoid((0.038, 1.625, 0.108), (0.010, 0.010, 0.008), 4, 8)
    mb.add_ellipsoid((-0.038, 1.625, 0.108), (0.010, 0.010, 0.008), 4, 8)

    # Eyelids (tagged for eyesClosed morph + Eyelids bone)
    mb.add_ellipsoid((0.038, 1.640, 0.103), (0.020, 0.007, 0.016), 6, 5, tag="eyelid")
    mb.add_ellipsoid((-0.038, 1.640, 0.103), (0.020, 0.007, 0.016), 6, 5, tag="eyelid")

    # Articulated Mouth & Jaw (tagged for mouthOpen / mouthSmile morphs + Jaw bone)
    mb.add_box((0.0, 1.548, 0.094), (0.044, 0.012, 0.020), 5, 9, tag="mouth")
    mb.add_ellipsoid((0.0, 1.526, 0.072), (0.054, 0.026, 0.042), 5, 5, tag="jaw")

    # Left Arm (white formal shirt sleeves + white serving towel draped over forearm)
    mb.add_cylinder((0.21, 1.26, 0.01), 0.046, 0.052, 0.24, 8, 1)
    mb.add_cylinder((0.23, 1.02, 0.03), 0.038, 0.044, 0.22, 9, 1)
    mb.add_box((0.23, 1.03, 0.060), (0.088, 0.21, 0.048), 9, 1)  # White serving towel
    mb.add_ellipsoid((0.23, 0.87, 0.05), (0.032, 0.044, 0.028), 10, 5)

    # Right Arm (white formal shirt sleeve + expressive hand)
    mb.add_cylinder((-0.21, 1.26, 0.01), 0.046, 0.052, 0.24, 12, 1)
    mb.add_cylinder((-0.23, 1.02, 0.03), 0.038, 0.044, 0.22, 13, 1)
    mb.add_ellipsoid((-0.23, 0.87, 0.05), (0.032, 0.044, 0.028), 14, 5)

    # Legs (Black slim formal trousers + polished shoes)
    mb.add_cylinder((0.10, 0.68, 0.0), 0.064, 0.074, 0.38, 15, 3)
    mb.add_cylinder((0.10, 0.29, 0.0), 0.048, 0.060, 0.38, 16, 3)
    mb.add_box((0.10, 0.045, 0.05), (0.084, 0.070, 0.19), 17, 4)

    mb.add_cylinder((-0.10, 0.68, 0.0), 0.064, 0.074, 0.38, 18, 3)
    mb.add_cylinder((-0.10, 0.29, 0.0), 0.048, 0.060, 0.38, 19, 3)
    mb.add_box((-0.10, 0.045, 0.05), (0.084, 0.070, 0.19), 20, 4)

    # Compute 5 Facial Morph Target POSITION deltas (same vertex count as positions)
    morph_names = ["mouthOpen", "mouthSmile", "eyesClosed", "browThink", "browSurprise"]
    morph_deltas: dict[str, list[tuple[float, float, float]]] = {m: [] for m in morph_names}
    for (vx, vy, vz), tag in zip(mb.positions, mb.tags):
        # mouthOpen
        if tag in ("mouth", "jaw"):
            morph_deltas["mouthOpen"].append((0.0, -0.022 if tag == "jaw" else -0.014, 0.003))
        else:
            morph_deltas["mouthOpen"].append((0.0, 0.0, 0.0))

        # mouthSmile
        if tag == "mouth":
            corner = abs(vx) / 0.025
            morph_deltas["mouthSmile"].append((0.004 if vx > 0 else -0.004, 0.006 * corner, 0.003))
        else:
            morph_deltas["mouthSmile"].append((0.0, 0.0, 0.0))

        # eyesClosed
        if tag == "eyelid":
            morph_deltas["eyesClosed"].append((0.0, -0.018, 0.004))
        else:
            morph_deltas["eyesClosed"].append((0.0, 0.0, 0.0))

        # browThink
        if tag == "brow_left":
            morph_deltas["browThink"].append((0.0, 0.008, 0.0))
        elif tag == "brow_right":
            morph_deltas["browThink"].append((0.0, -0.005, 0.0))
        else:
            morph_deltas["browThink"].append((0.0, 0.0, 0.0))

        # browSurprise
        if tag in ("brow_left", "brow_right"):
            morph_deltas["browSurprise"].append((0.0, 0.014, 0.0))
        else:
            morph_deltas["browSurprise"].append((0.0, 0.0, 0.0))

    bin_chunks = bytearray()
    buffer_views: list[dict] = []
    accessors: list[dict] = []

    def append_bytes(raw: bytes, target: int | None = None) -> int:
        while len(bin_chunks) % 4 != 0:
            bin_chunks.append(0)
        offset = len(bin_chunks)
        bin_chunks.extend(raw)
        bv = {"buffer": 0, "byteOffset": offset, "byteLength": len(raw)}
        if target is not None:
            bv["target"] = target
        bv_idx = len(buffer_views)
        buffer_views.append(bv)
        return bv_idx

    pos_bytes = b"".join(struct.pack("<3f", *p) for p in mb.positions)
    bv_pos = append_bytes(pos_bytes, 34962)
    xs = [p[0] for p in mb.positions]
    ys = [p[1] for p in mb.positions]
    zs = [p[2] for p in mb.positions]
    acc_pos = len(accessors)
    accessors.append({
        "bufferView": bv_pos,
        "componentType": 5126,
        "count": len(mb.positions),
        "type": "VEC3",
        "min": [min(xs), min(ys), min(zs)],
        "max": [max(xs), max(ys), max(zs)],
    })

    norm_bytes = b"".join(struct.pack("<3f", *n) for n in mb.normals)
    bv_norm = append_bytes(norm_bytes, 34962)
    acc_norm = len(accessors)
    accessors.append({
        "bufferView": bv_norm,
        "componentType": 5126,
        "count": len(mb.normals),
        "type": "VEC3",
    })

    joint_bytes = b"".join(struct.pack("<4B", *j) for j in mb.joints)
    bv_joint = append_bytes(joint_bytes, 34962)
    acc_joint = len(accessors)
    accessors.append({
        "bufferView": bv_joint,
        "componentType": 5121,
        "count": len(mb.joints),
        "type": "VEC4",
    })

    weight_bytes = b"".join(struct.pack("<4f", *w) for w in mb.weights)
    bv_weight = append_bytes(weight_bytes, 34962)
    acc_weight = len(accessors)
    accessors.append({
        "bufferView": bv_weight,
        "componentType": 5126,
        "count": len(mb.weights),
        "type": "VEC4",
    })

    # Morph target accessors
    morph_target_dicts: list[dict[str, int]] = []
    for m_name in morph_names:
        deltas = morph_deltas[m_name]
        d_bytes = b"".join(struct.pack("<3f", *d) for d in deltas)
        bv_d = append_bytes(d_bytes, 34962)
        dxs = [d[0] for d in deltas]
        dys = [d[1] for d in deltas]
        dzs = [d[2] for d in deltas]
        acc_d = len(accessors)
        accessors.append({
            "bufferView": bv_d,
            "componentType": 5126,
            "count": len(deltas),
            "type": "VEC3",
            "min": [min(dxs), min(dys), min(dzs)],
            "max": [max(dxs), max(dys), max(dzs)],
        })
        morph_target_dicts.append({"POSITION": acc_d})

    gltf_prims: list[dict] = []
    for mat_idx, inds in mb.primitives:
        idx_bytes = b"".join(struct.pack("<H", idx) for idx in inds)
        bv_idx = append_bytes(idx_bytes, 34963)
        acc_idx = len(accessors)
        accessors.append({
            "bufferView": bv_idx,
            "componentType": 5123,
            "count": len(inds),
            "type": "SCALAR",
        })
        gltf_prims.append({
            "attributes": {
                "POSITION": acc_pos,
                "NORMAL": acc_norm,
                "JOINTS_0": acc_joint,
                "WEIGHTS_0": acc_weight,
            },
            "indices": acc_idx,
            "material": mat_idx,
            "targets": morph_target_dicts,
        })

    ibm_bytes = b"".join(struct.pack("<16f", *_mat4_inv_translate(*b[2])) for b in bones)
    bv_ibm = append_bytes(ibm_bytes)
    acc_ibm = len(accessors)
    accessors.append({
        "bufferView": bv_ibm,
        "componentType": 5126,
        "count": len(bones),
        "type": "MAT4",
    })

    # Build 8 embedded glTF AnimationClips for THREE.AnimationMixer
    # Node indices: bone i -> node (2 + i)
    # 1=Spine(3), 2=Chest(4), 4=Head(6), 8=LeftUpperArm(10), 9=LeftForearm(11), 12=RightUpperArm(14), 13=RightForearm(15)
    def add_clip(name: str, tracks: dict[int, list[tuple[float, tuple[float, float, float]]]]) -> dict:
        channels: list[dict] = []
        samplers: list[dict] = []
        for bone_idx, keyframes in tracks.items():
            times = [kf[0] for kf in keyframes]
            quats = [_euler_to_quat(*kf[1]) for kf in keyframes]
            t_bytes = b"".join(struct.pack("<f", t) for t in times)
            q_bytes = b"".join(struct.pack("<4f", *q) for q in quats)
            bv_t = append_bytes(t_bytes)
            bv_q = append_bytes(q_bytes)
            acc_t = len(accessors)
            accessors.append({
                "bufferView": bv_t,
                "componentType": 5126,
                "count": len(times),
                "type": "SCALAR",
                "min": [min(times)],
                "max": [max(times)],
            })
            acc_q = len(accessors)
            accessors.append({
                "bufferView": bv_q,
                "componentType": 5126,
                "count": len(quats),
                "type": "VEC4",
            })
            samp_idx = len(samplers)
            samplers.append({"input": acc_t, "interpolation": "LINEAR", "output": acc_q})
            channels.append({"sampler": samp_idx, "target": {"node": 2 + bone_idx, "path": "rotation"}})
        return {"name": name, "channels": channels, "samplers": samplers}

    gltf_animations = [
        add_clip("IDLE", {
            1: [(0.0, (0.02, -0.02, 0.0)), (1.5, (0.04, 0.02, 0.0)), (3.0, (0.02, -0.02, 0.0))],
            4: [(0.0, (0.01, -0.03, 0.0)), (1.5, (0.03, 0.03, 0.0)), (3.0, (0.01, -0.03, 0.0))],
            8: [(0.0, (-0.36, 0.0, 0.14)), (3.0, (-0.36, 0.0, 0.14))],
            9: [(0.0, (-1.05, 0.0, 0.0)), (3.0, (-1.05, 0.0, 0.0))],
            12: [(0.0, (-0.08, 0.0, -0.14)), (1.5, (-0.10, 0.0, -0.12)), (3.0, (-0.08, 0.0, -0.14))],
            13: [(0.0, (-0.25, 0.0, 0.0)), (3.0, (-0.25, 0.0, 0.0))],
        }),
        add_clip("GREETING", {
            4: [(0.0, (0.02, 0.04, 0.06)), (0.6, (0.02, -0.04, 0.08)), (1.2, (0.02, 0.04, 0.06))],
            8: [(0.0, (-0.36, 0.0, 0.14)), (1.2, (-0.36, 0.0, 0.14))],
            9: [(0.0, (-1.05, 0.0, 0.0)), (1.2, (-1.05, 0.0, 0.0))],
            12: [(0.0, (-0.45, 0.0, -1.15)), (1.2, (-0.45, 0.0, -1.15))],
            13: [(0.0, (-0.95, 0.0, -0.25)), (0.3, (-0.95, 0.0, 0.25)), (0.6, (-0.95, 0.0, -0.25)), (0.9, (-0.95, 0.0, 0.25)), (1.2, (-0.95, 0.0, -0.25))],
        }),
        add_clip("LISTENING", {
            1: [(0.0, (0.04, 0.0, 0.0)), (1.5, (0.05, 0.0, 0.0)), (3.0, (0.04, 0.0, 0.0))],
            4: [(0.0, (-0.03, 0.0, -0.10)), (1.5, (-0.02, 0.03, -0.12)), (3.0, (-0.03, 0.0, -0.10))],
            8: [(0.0, (-0.36, 0.0, 0.14)), (3.0, (-0.36, 0.0, 0.14))],
            9: [(0.0, (-1.05, 0.0, 0.0)), (3.0, (-1.05, 0.0, 0.0))],
            12: [(0.0, (-0.22, 0.0, -0.15)), (3.0, (-0.22, 0.0, -0.15))],
            13: [(0.0, (-0.58, 0.0, 0.0)), (3.0, (-0.58, 0.0, 0.0))],
        }),
        add_clip("THINKING", {
            4: [(0.0, (-0.06, -0.10, 0.09)), (1.4, (-0.04, -0.14, 0.11)), (2.8, (-0.06, -0.10, 0.09))],
            8: [(0.0, (-0.36, 0.0, 0.14)), (2.8, (-0.36, 0.0, 0.14))],
            9: [(0.0, (-1.05, 0.0, 0.0)), (2.8, (-1.05, 0.0, 0.0))],
            12: [(0.0, (-0.86, 0.0, -0.22)), (2.8, (-0.86, 0.0, -0.22))],
            13: [(0.0, (-1.42, 0.0, 0.18)), (2.8, (-1.42, 0.0, 0.18))],
        }),
        add_clip("SPEAKING", {
            4: [(0.0, (0.02, -0.05, 0.0)), (0.7, (0.05, 0.05, 0.02)), (1.4, (0.02, -0.05, 0.0))],
            8: [(0.0, (-0.38, 0.0, 0.18)), (0.7, (-0.42, 0.0, 0.22)), (1.4, (-0.38, 0.0, 0.18))],
            9: [(0.0, (-1.02, 0.0, 0.0)), (1.4, (-1.02, 0.0, 0.0))],
            12: [(0.0, (-0.42, 0.0, -0.28)), (0.7, (-0.52, 0.0, -0.42)), (1.4, (-0.42, 0.0, -0.28))],
            13: [(0.0, (-0.82, 0.0, 0.0)), (0.7, (-0.98, 0.0, 0.08)), (1.4, (-0.82, 0.0, 0.0))],
        }),
        add_clip("EXPLAINING", {
            1: [(0.0, (0.03, 0.04, 0.0)), (1.0, (0.05, -0.04, 0.0)), (2.0, (0.03, 0.04, 0.0))],
            4: [(0.0, (0.02, 0.06, 0.04)), (1.0, (0.04, -0.06, -0.03)), (2.0, (0.02, 0.06, 0.04))],
            8: [(0.0, (-0.45, 0.0, 0.28)), (1.0, (-0.52, 0.0, 0.34)), (2.0, (-0.45, 0.0, 0.28))],
            9: [(0.0, (-0.92, 0.0, 0.0)), (2.0, (-0.92, 0.0, 0.0))],
            12: [(0.0, (-0.48, 0.0, -0.35)), (1.0, (-0.58, 0.0, -0.45)), (2.0, (-0.48, 0.0, -0.35))],
            13: [(0.0, (-0.75, 0.0, 0.0)), (2.0, (-0.75, 0.0, 0.0))],
        }),
        add_clip("POINTING", {
            1: [(0.0, (0.02, -0.14, 0.0)), (1.5, (0.02, -0.14, 0.0))],
            4: [(0.0, (0.02, -0.16, 0.0)), (1.5, (0.02, -0.16, 0.0))],
            8: [(0.0, (-0.36, 0.0, 0.14)), (1.5, (-0.36, 0.0, 0.14))],
            9: [(0.0, (-1.05, 0.0, 0.0)), (1.5, (-1.05, 0.0, 0.0))],
            12: [(0.0, (-0.95, 0.0, -0.55)), (1.5, (-0.95, 0.0, -0.55))],
            13: [(0.0, (-0.25, 0.0, 0.0)), (1.5, (-0.25, 0.0, 0.0))],
        }),
        add_clip("GOODBYE", {
            1: [(0.0, (0.07, 0.0, 0.0)), (1.2, (0.07, 0.0, 0.0))],
            4: [(0.0, (0.06, 0.0, 0.0)), (1.2, (0.06, 0.0, 0.0))],
            8: [(0.0, (-0.36, 0.0, 0.14)), (1.2, (-0.36, 0.0, 0.14))],
            9: [(0.0, (-1.05, 0.0, 0.0)), (1.2, (-1.05, 0.0, 0.0))],
            12: [(0.0, (-0.40, 0.0, -1.08)), (1.2, (-0.40, 0.0, -1.08))],
            13: [(0.0, (-0.88, 0.0, -0.22)), (0.3, (-0.88, 0.0, 0.22)), (0.6, (-0.88, 0.0, -0.22)), (0.9, (-0.88, 0.0, 0.22)), (1.2, (-0.88, 0.0, -0.22))],
        }),
    ]

    children_map: dict[int, list[int]] = {}
    for bi, (_, parent, _) in enumerate(bones):
        if parent is not None:
            children_map.setdefault(parent, []).append(2 + bi)

    nodes: list[dict] = [
        {"name": "WaiterRoot", "children": [1, 2]},
        {"name": "WaiterMesh", "mesh": 0, "skin": 0},
    ]
    for bi, (name, parent, wpos) in enumerate(bones):
        if parent is None:
            rel = wpos
        else:
            ppos = bones[parent][2]
            rel = (wpos[0] - ppos[0], wpos[1] - ppos[1], wpos[2] - ppos[2])
        node_obj: dict = {
            "name": name,
            "translation": [round(rel[0], 5), round(rel[1], 5), round(rel[2], 5)],
        }
        if bi in children_map:
            node_obj["children"] = children_map[bi]
        nodes.append(node_obj)

    gltf_json = {
        "asset": {"version": "2.0", "generator": "DishCheck 3D Waiter Builder"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": nodes,
        "meshes": [
            {
                "name": "WaiterCharacter",
                "primitives": gltf_prims,
                "extras": {"targetNames": morph_names},
            }
        ],
        "skins": [
            {
                "name": "WaiterSkeleton",
                "inverseBindMatrices": acc_ibm,
                "skeleton": 2,
                "joints": [2 + i for i in range(len(bones))],
            }
        ],
        "materials": [
            {
                "name": m_name,
                "pbrMetallicRoughness": {
                    "baseColorFactor": rgba,
                    "metallicFactor": metal,
                    "roughnessFactor": rough,
                },
            }
            for (m_name, rgba, metal, rough) in materials_spec
        ],
        "animations": gltf_animations,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_chunks)}],
    }

    json_bytes = json.dumps(gltf_json, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "
    while len(bin_chunks) % 4 != 0:
        bin_chunks.append(0)

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_chunks)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total_len))
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack("<II", len(bin_chunks), 0x004E4942))
        f.write(bin_chunks)


if __name__ == "__main__":
    target = Path(__file__).resolve().parent.parent / "public" / "models" / "waiter.glb"
    build_waiter_glb(target)
    print(f"Generated {target} ({target.stat().st_size} bytes)")
