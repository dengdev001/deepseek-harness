"""使用固定版本的多语句向量模型，首次下载后在本机编码。模型文件不进入 Git。"""
import hashlib
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from shutil import copyfileobj

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

REVISION = "2c4055b12046f11709e9df2c122e59ffbdc2f900"
MODEL_DIR = Path(os.environ["LOCALAPPDATA"]) / "ZBrain/models/minilm-2c4055b"
FILES = {
    "tokenizer.json": "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
    "onnx/model_quantized.onnx": "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc",
}


def install():
    """国内镜像优先，校验模型与分词器内容后原子替换缓存文件。"""
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for remote, digest in FILES.items():
        dest = MODEL_DIR / Path(remote).name
        if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest:
            continue
        for host in ("https://hf-mirror.com", "https://huggingface.co"):
            url = f"{host}/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/{REVISION}/{remote}"
            with NamedTemporaryFile(dir=MODEL_DIR, delete=False) as temp:
                path = Path(temp.name)
            try:
                with urlopen(url, timeout=90) as source, path.open("wb") as out:
                    copyfileobj(source, out)
                if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError("模型文件校验失败")
                path.replace(dest)
                break
            except (OSError, ValueError) as error:
                print(f"{host} 模型下载失败：{error}", file=sys.stderr, flush=True)
                if host.endswith("huggingface.co"):
                    raise
            finally:
                path.unlink(missing_ok=True)


class Encoder:
    """按词元分段保留长 OCR 和控件树的后半部分；重叠片段减少跨段遗漏。"""

    def __init__(self):
        self.tokens = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self.tokens.no_truncation()
        self.tokens.no_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(MODEL_DIR / "model_quantized.onnx"), sess_options=options,
                                            providers=["CPUExecutionProvider"])

    def passages(self, text):
        """批内长度固定为单段实际长度，均值池化后归一化以支持余弦距离。"""
        ids = self.tokens.encode(text, add_special_tokens=False).ids
        for start in range(0, max(1, len(ids)), 110):
            tokens = [self.tokens.token_to_id("<s>")] + ids[start:start + 126] + [self.tokens.token_to_id("</s>")]
            data = np.array([tokens], dtype=np.int64)
            inputs = {"input_ids": data, "attention_mask": np.ones_like(data), "token_type_ids": np.zeros_like(data)}
            args = {item.name: inputs[item.name] for item in self.session.get_inputs()}
            vector = self.session.run(None, args)[0][0].mean(axis=0)
            yield (vector / np.linalg.norm(vector)).tolist()
            if start + 126 >= len(ids):
                break

    def query(self, text):
        """长查询采用各段平均方向，与事件片段使用同一模型。"""
        vector = np.mean(list(self.passages(text)), axis=0)
        return (vector / np.linalg.norm(vector)).tolist()


if __name__ == "__main__":
    install()
