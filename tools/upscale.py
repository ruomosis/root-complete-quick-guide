"""Ingranditore Real-ESRGAN (x4, modello "anime 6B", adatto a illustrazioni) senza PyTorch.

- PthReader: legge i pesi da un .pth (formato zip) con un unpickler minimale e numpy.
- RRDBNetOnnx: ricostruisce la rete RRDBNet come grafo ONNX.
- Upscaler: esegue il modello a tasselli sovrapposti (memoria limitata), gestendo anche l'alpha.
Uso da riga di comando: python3 -I upscale.py modello.pth in.png out.png [fattore]
"""
from __future__ import annotations

import pickle
import sys
import zipfile
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import TensorProto, helper, numpy_helper
from PIL import Image


# ------------------------------------------------------------------ lettura pesi
class PthReader:
    DTYPES = {"FloatStorage": np.float32, "HalfStorage": np.float16, "DoubleStorage": np.float64,
              "LongStorage": np.int64, "IntStorage": np.int32}

    def __init__(self, path: Path):
        self.zip = zipfile.ZipFile(path)
        self.prefix = self.zip.namelist()[0].split("/")[0]

    def load(self) -> dict[str, np.ndarray]:
        reader = self

        class _Storage:
            def __init__(self, name):
                self.dtype = PthReader.DTYPES[name]

        class _Unpickler(pickle.Unpickler):
            def find_class(self, module, name):
                if module == "torch._utils" and name == "_rebuild_tensor_v2":
                    return _rebuild
                if module == "torch" and name.endswith("Storage"):
                    return _Storage(name)
                if module == "collections" and name == "OrderedDict":
                    import collections
                    return collections.OrderedDict
                raise pickle.UnpicklingError(f"classe non ammessa: {module}.{name}")

            def persistent_load(self, pid):
                _, storage, key, _location, _n = pid
                raw = reader.zip.read(f"{reader.prefix}/data/{key}")
                return np.frombuffer(raw, dtype=storage.dtype)

        def _rebuild(storage, offset, size, stride, *_):
            if not size:
                return storage[offset:offset + 1].reshape(())
            itemsize = storage.itemsize
            return np.lib.stride_tricks.as_strided(storage[offset:], shape=size,
                                                   strides=[s * itemsize for s in stride]).copy()

        obj = _Unpickler(self.zip.open(f"{self.prefix}/data.pkl")).load()
        for key in ("params_ema", "params"):
            if isinstance(obj, dict) and key in obj:
                return dict(obj[key])
        return dict(obj)


# ------------------------------------------------------------------ grafo ONNX
class RRDBNetOnnx:
    def __init__(self, weights: dict[str, np.ndarray], num_block: int, scale: int = 4):
        self.w, self.num_block, self.scale = weights, num_block, scale
        self.nodes, self.inits, self._n = [], [], 0

    def _name(self, p):
        self._n += 1
        return f"{p}_{self._n}"

    def conv(self, x, key):
        w, b = key + ".weight", key + ".bias"
        if w not in {i.name for i in self.inits}:
            self.inits += [numpy_helper.from_array(self.w[w].astype(np.float32), w),
                           numpy_helper.from_array(self.w[b].astype(np.float32), b)]
        out = self._name("conv")
        self.nodes.append(helper.make_node("Conv", [x, w, b], [out], pads=[1, 1, 1, 1], kernel_shape=[3, 3]))
        return out

    def lrelu(self, x):
        out = self._name("lrelu")
        self.nodes.append(helper.make_node("LeakyRelu", [x], [out], alpha=0.2))
        return out

    def op(self, kind, inputs, **kw):
        out = self._name(kind.lower())
        self.nodes.append(helper.make_node(kind, inputs, [out], **kw))
        return out

    def const(self, value):
        name = self._name("c")
        self.inits.append(numpy_helper.from_array(np.array(value, np.float32), name))
        return name

    def rdb(self, x, key):
        x1 = self.lrelu(self.conv(x, f"{key}.conv1"))
        x2 = self.lrelu(self.conv(self.op("Concat", [x, x1], axis=1), f"{key}.conv2"))
        x3 = self.lrelu(self.conv(self.op("Concat", [x, x1, x2], axis=1), f"{key}.conv3"))
        x4 = self.lrelu(self.conv(self.op("Concat", [x, x1, x2, x3], axis=1), f"{key}.conv4"))
        x5 = self.conv(self.op("Concat", [x, x1, x2, x3, x4], axis=1), f"{key}.conv5")
        return self.op("Add", [self.op("Mul", [x5, self.const(0.2)]), x])

    def up2(self, x):
        scales = self.const([1, 1, 2, 2])
        return self.op("Resize", [x, "", scales], mode="nearest")

    def build(self) -> onnx.ModelProto:
        feat = self.conv("input", "conv_first")
        h = feat
        for i in range(self.num_block):
            r = self.rdb(self.rdb(self.rdb(h, f"body.{i}.rdb1"), f"body.{i}.rdb2"), f"body.{i}.rdb3")
            h = self.op("Add", [self.op("Mul", [r, self.const(0.2)]), h])
        feat = self.op("Add", [feat, self.conv(h, "conv_body")])
        feat = self.lrelu(self.conv(self.up2(feat), "conv_up1"))
        feat = self.lrelu(self.conv(self.up2(feat), "conv_up2"))
        out = self.conv(self.lrelu(self.conv(feat, "conv_hr")), "conv_last")
        self.nodes.append(helper.make_node("Identity", [out], ["output"]))
        graph = helper.make_graph(
            self.nodes, "rrdbnet",
            [helper.make_tensor_value_info("input", TensorProto.FLOAT, [1, 3, "h", "w"])],
            [helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, 3, "H", "W"])], self.inits)
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
        model.ir_version = 8  # compatibile con le versioni di onnxruntime più diffuse
        return model


def convert(pth: Path, out: Path) -> Path:
    w = PthReader(pth).load()
    blocks = len({k.split(".")[1] for k in w if k.startswith("body.") and ".rdb1." in k})
    model = RRDBNetOnnx(w, blocks).build()
    onnx.checker.check_model(model)
    onnx.save(model, out)
    return out


# ------------------------------------------------------------------ esecuzione
class Upscaler:
    SCALE = 4

    def __init__(self, onnx_path: Path, tile: int = 192, overlap: int = 16, threads: int = 4):
        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(onnx_path), so, providers=["CPUExecutionProvider"])
        self.tile, self.overlap = tile, overlap

    def _run(self, rgb: np.ndarray) -> np.ndarray:
        """rgb float32 HxWx3 in [0,1] -> (4H)x(4W)x3, a tasselli con fusione morbida."""
        h, w, _ = rgb.shape
        s, t, o = self.SCALE, self.tile, self.overlap
        out = np.zeros((h * s, w * s, 3), np.float32)
        weight = np.zeros((h * s, w * s, 1), np.float32)
        for y in range(0, h, t):
            for x in range(0, w, t):
                y0, x0 = max(0, y - o), max(0, x - o)
                y1, x1 = min(h, y + t + o), min(w, x + t + o)
                patch = rgb[y0:y1, x0:x1].transpose(2, 0, 1)[None]
                res = self.sess.run(None, {"input": np.ascontiguousarray(patch)})[0][0].transpose(1, 2, 0)
                ph, pw = res.shape[:2]
                wy = np.minimum(np.arange(ph) + 1, np.arange(ph)[::-1] + 1).clip(max=o * s) / (o * s)
                wx = np.minimum(np.arange(pw) + 1, np.arange(pw)[::-1] + 1).clip(max=o * s) / (o * s)
                if y0 == 0: wy[: o * s] = 1
                if x0 == 0: wx[: o * s] = 1
                if y1 == h: wy[-o * s:] = 1
                if x1 == w: wx[-o * s:] = 1
                wgt = (wy[:, None] * wx[None, :])[..., None].astype(np.float32)
                out[y0 * s:y1 * s, x0 * s:x1 * s] += res * wgt
                weight[y0 * s:y1 * s, x0 * s:x1 * s] += wgt
        return np.clip(out / np.maximum(weight, 1e-6), 0, 1)

    def upscale(self, img: Image.Image, factor: float = 4.0) -> Image.Image:
        has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        rgba = img.convert("RGBA") if has_alpha else None
        rgb = np.asarray(img.convert("RGB"), np.float32) / 255.0
        up = Image.fromarray((self._run(rgb) * 255 + 0.5).astype(np.uint8))
        if has_alpha:  # l'alpha si ingrandisce passando dal modello come immagine in scala di grigi
            a = np.asarray(rgba.split()[3], np.float32)[..., None].repeat(3, axis=2) / 255.0
            up_a = Image.fromarray((self._run(a).mean(axis=2) * 255 + 0.5).astype(np.uint8))
            up.putalpha(up_a)
        if factor != self.SCALE:
            size = (round(img.width * factor), round(img.height * factor))
            up = up.resize(size, Image.LANCZOS)
        return up


if __name__ == "__main__":
    pth, src, dst = map(Path, sys.argv[1:4])
    factor = float(sys.argv[4]) if len(sys.argv) > 4 else 4.0
    onnx_path = pth.with_suffix(".onnx")
    if not onnx_path.exists():
        convert(pth, onnx_path)
    Upscaler(onnx_path).upscale(Image.open(src), factor).save(dst)
